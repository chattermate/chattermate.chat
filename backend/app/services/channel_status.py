"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

Channel delivery receipts (sent / delivered / read / failed) applied to the
stored messages they belong to.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from app.channels.app_hooks import ChannelEvent, EventKind, emit_channel_event, status_event_id
from app.channels.base import DeliveryState, StatusEvent
from app.core.logger import get_logger
from app.core.redis import get_redis
from app.database import close_session, release_connection, session_off_loop
from app.models.chat_history import ChatHistory
from app.repositories.channels import ChannelAccountRepository
from app.repositories.chat import ChatRepository
from app.services.channel_send_problems import track_receipt
from app.services.delivery_failures import emit_message_status, message_status_payload
from app.services.channel_task_limit import channel_task

logger = get_logger(__name__)

# A receipt can arrive before the send that produced it has stored the
# message id (the Graph response and the webhook race). It waits here until
# record_sent picks it up; long enough to cover the race, short enough that a
# receipt for a message we never stored doesn't linger.
PENDING_KEY = "channel_status_pending:{account_id}:{message_id}"
PENDING_TTL_SECONDS = 600

# A reply's files go out as platform messages of their own, after its text. The
# row keeps the text's id; these lead a receipt for a file to the same row.
SENT_FILE_KEY = "channel_sent_file:{account_id}:{message_id}"
SENT_FILE_TTL_SECONDS = 24 * 60 * 60

# Receipts can arrive out of order and more than once, so a status only
# replaces one it outranks. FAILED replaces sent/delivered but never READ:
# a message the customer read was delivered, whatever arrives after.
# Keyed by the stored value (chat_history.channel_status).
_RANK = {DeliveryState.SENT.value: 0, DeliveryState.DELIVERED.value: 1, DeliveryState.READ.value: 2}


@dataclass(frozen=True)
class _Sent:
    """The stored message a platform id belongs to."""
    message: ChatHistory
    # The id is one of its files', not its text's
    is_file: bool = False


def replaceable_by(new: DeliveryState) -> Set[str]:
    """The stored statuses receipt `new` may overwrite (no status at all is
    always overwritten)."""
    if new == DeliveryState.FAILED:
        return {DeliveryState.SENT.value, DeliveryState.DELIVERED.value}
    return {state for state, rank in _RANK.items() if rank < _RANK[new.value]}


@channel_task
async def process_status_event(account_id: UUID, event: StatusEvent) -> None:
    """Apply one receipt from a channel webhook. Runs from a BackgroundTask
    with its own DB session."""
    db = await session_off_loop()
    try:
        account = ChannelAccountRepository(db).get_by_id(account_id)
        if account is None:
            return
        await track_receipt(db, account, event)
        organization_id = account.organization_id
        announcement = ChannelEvent(
            kind=EventKind.STATUS,
            event_id=status_event_id(account.id, event.external_message_id, event.status.value),
            organization_id=organization_id,
            channel_account_id=account.id,
            occurred_at=event.timestamp or datetime.now(timezone.utc),
            status=event,
        )
        # Receipts come in bursts: don't hold a request's connection slot
        # while extensions take their time
        release_connection(db)
        # Announced before matching: extensions count every receipt, including
        # ones for messages ChatterMate never stored.
        await emit_channel_event(announcement)
        sent = _find_sent(db, account_id, organization_id, event.external_message_id)
        if sent is None:
            _park(account_id, event)
            # record_sent may have stored the id and drained the queue between
            # the lookup and the park; look again so the receipt isn't stranded.
            sent = _find_sent(db, account_id, organization_id, event.external_message_id)
            if sent is None:
                return
            for parked in _take_parked(account_id, event.external_message_id):
                await _apply(db, sent, parked)
            return
        await _apply(db, sent, event)
    except Exception as e:
        logger.error(f"Error processing channel status event: {e}", exc_info=True)
    finally:
        close_session(db)


async def record_sent(db: Session, message_id: int, account_id: UUID,
                      external_message_id: str) -> None:
    """Store the platform id of a message we just sent, then apply any
    receipts that arrived before it."""
    message = ChatRepository(db).set_external_message_id(message_id, external_message_id)
    if message is None:
        return
    for event in _take_parked(account_id, external_message_id):
        await _apply(db, _Sent(message), event)


async def record_file_sent(db: Session, message_id: int, account_id: UUID,
                           external_message_id: str) -> None:
    """The same for a file of that message, so one the platform turns down
    later is reported on it."""
    redis = get_redis()
    if redis is None:
        return
    redis.set(_sent_file_key(account_id, external_message_id), message_id, ex=SENT_FILE_TTL_SECONDS)
    message = db.get(ChatHistory, message_id)
    if message is None:
        return
    for event in _take_parked(account_id, external_message_id):
        await _apply(db, _Sent(message, is_file=True), event)


def _find_sent(db: Session, account_id: UUID, organization_id: UUID,
               external_message_id: str) -> Optional[_Sent]:
    message = ChatRepository(db).get_by_external_message_id(organization_id, external_message_id)
    if message is not None:
        return _Sent(message)
    message_id = _message_of_file(account_id, external_message_id)
    if message_id is None:
        return None
    message = db.query(ChatHistory).filter(
        ChatHistory.id == message_id, ChatHistory.organization_id == organization_id).first()
    return _Sent(message, is_file=True) if message is not None else None


def _message_of_file(account_id: UUID, external_message_id: str) -> Optional[int]:
    redis = get_redis()
    if redis is None:
        return None
    try:
        message_id = redis.get(_sent_file_key(account_id, external_message_id))
    except Exception as e:
        logger.warning(f"Could not look up a sent file: {e}")
        return None
    return int(message_id) if message_id is not None else None


def _sent_file_key(account_id: UUID, external_message_id: str) -> str:
    return SENT_FILE_KEY.format(account_id=account_id, message_id=external_message_id)


async def _apply(db: Session, sent: _Sent, event: StatusEvent) -> None:
    message = sent.message
    # The text's receipts speak for the message, except that a file never
    # arrived: that counts even once the text was read
    if sent.is_file and event.status != DeliveryState.FAILED:
        return
    replaceable = set(_RANK) if sent.is_file else replaceable_by(event.status)
    chat_repo = ChatRepository(db)
    advanced = chat_repo.advance_channel_status(
        message.id, event.status.value, event.timestamp or datetime.now(timezone.utc), replaceable)
    if not advanced:
        return
    db.refresh(message)
    if event.status == DeliveryState.FAILED:
        # Meta can accept a send and fail it later; this is the only place
        # that failure becomes visible.
        # Blocked: the platform refused it because of the account, which the
        # inbox explains rather than leaving it to look like our failure
        chat_repo.mark_delivery_failed(message.id, event.error, blocked=event.account_blocked,
                                       code=event.error_code)
        db.refresh(message)
    await emit_message_status(db, message_status_payload(
        message.id, message.session_id, message.attributes,
        external_message_id=message.external_message_id,
        channel_status=message.channel_status), message.organization_id)


def _pending_key(account_id: UUID, external_message_id: str) -> str:
    return PENDING_KEY.format(account_id=account_id, message_id=external_message_id)


def _park(account_id: UUID, event: StatusEvent) -> None:
    redis = get_redis()
    if redis is None:
        return
    key = _pending_key(account_id, event.external_message_id)
    try:
        pipe = redis.pipeline()
        pipe.rpush(key, _serialize(event))
        pipe.expire(key, PENDING_TTL_SECONDS)
        pipe.execute()
    except Exception as e:
        logger.warning(f"Could not park channel status event: {e}")


def _take_parked(account_id: UUID, external_message_id: str) -> List[StatusEvent]:
    redis = get_redis()
    if redis is None:
        return []
    key = _pending_key(account_id, external_message_id)
    try:
        pipe = redis.pipeline()
        pipe.lrange(key, 0, -1)
        pipe.delete(key)
        raw_events, _ = pipe.execute()
    except Exception as e:
        logger.warning(f"Could not read parked channel status events: {e}")
        return []
    return [_deserialize(raw, external_message_id) for raw in raw_events or []]


def _serialize(event: StatusEvent) -> str:
    # Only what _apply uses — no recipient number or pricing sits in Redis
    return json.dumps({
        'status': event.status.value,
        'timestamp': event.timestamp.isoformat() if event.timestamp else None,
        'error': event.error,
        'error_code': event.error_code,
        'account_blocked': event.account_blocked,
    })


def _deserialize(raw: str, external_message_id: str) -> StatusEvent:
    data = json.loads(raw)
    return StatusEvent(
        external_account_id="",
        external_message_id=external_message_id,
        recipient_id="",
        status=DeliveryState(data['status']),
        timestamp=datetime.fromisoformat(data['timestamp']) if data['timestamp'] else None,
        error=data.get('error'),
        error_code=data.get('error_code'),
        account_blocked=bool(data.get('account_blocked')),
    )
