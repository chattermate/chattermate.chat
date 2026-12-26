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

A person closing a conversation from the inbox.

The close and its closing message are stored together, under a lock on the
conversation, before anyone is told: the inbox shows a chat closed only once
this has returned (a close sent over the socket could be lost and still
reported as done, #614). A second close, a retry or a click from another tab,
finds it closed and writes nothing, so the customer hears the closing
message once.
"""

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.channels.constants import MessageSource, is_widget_channel
from app.core.logger import get_logger
from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.services.agent_rooms import emit_to_org_inbox
from app.services.delivery_failures import report_delivery_failure
from app.services.message_delivery import DeliveryResult, deliver_to_customer
from app.services.notice_language import in_customer_language
from app.utils.uuids import as_uuid

logger = get_logger(__name__)

CLOSING_MESSAGE = "Thank you for contacting us."
# Only the widget can show a rating; elsewhere it's a question they can't answer
RATING_QUESTION = "Do you mind rating our service?"
AGENT_REQUEST = "AGENT_REQUEST"
AGENT_CLOSE_DESCRIPTION = "Agent manually ended the chat"
NOT_THE_HOLDER = "Only the person handling this chat can close it"
NOT_SENT = "The closing message could not be sent."


@dataclass
class CloseRefused(Exception):
    status_code: int
    detail: str


def asks_for_rating(channel: Optional[str], request_rating: bool) -> bool:
    return request_rating and is_widget_channel(channel)


def closing_message(ask_rating: bool) -> str:
    return f"{CLOSING_MESSAGE} {RATING_QUESTION}" if ask_rating else CLOSING_MESSAGE


def _locked(db: Session, session_id: UUID) -> Optional[SessionToAgent]:
    """The conversation, read fresh under a row lock: a close running at the
    same moment waits here, then finds it closed."""
    return (db.query(SessionToAgent)
            .filter(SessionToAgent.session_id == session_id)
            .with_for_update()
            .populate_existing()
            .first())


def _store_close(db: Session, session_id: UUID, user_id: UUID, request_rating: bool
                 ) -> tuple[Optional[SessionToAgent], Optional[ChatHistory]]:
    """Close it and write the closing message in one transaction.

    (conversation, message); message is None when it was already closed.
    """
    try:
        session = _locked(db, session_id)
        if session is None:
            raise CloseRefused(404, "Chat session not found")
        if session.status == SessionStatus.CLOSED:
            db.rollback()
            return session, None
        if session.user_id != user_id:
            raise CloseRefused(403, NOT_THE_HOLDER)

        ask_rating = asks_for_rating(session.channel, request_rating)
        message = ChatHistory(
            message=in_customer_language(db, session.session_id, closing_message(ask_rating)),
            message_type="system",
            session_id=session.session_id,
            organization_id=session.organization_id,
            agent_id=session.agent_id,
            customer_id=session.customer_id,
            user_id=session.user_id,
            attributes={
                "end_chat": True,
                "request_rating": ask_rating,
                "end_chat_reason": AGENT_REQUEST,
                "end_chat_description": AGENT_CLOSE_DESCRIPTION,
            },
        )
        db.add(message)
        # closed_at is stamped by the model on the status change
        session.status = SessionStatus.CLOSED
        db.commit()
        db.refresh(message)
        return session, message
    except Exception:
        db.rollback()
        raise


def _customer_payload(message: ChatHistory) -> dict:
    """The closing message as the widget and channel senders take it."""
    attributes = message.attributes or {}
    return {
        'message': message.message,
        'message_id': message.id,
        'type': 'agent_message',
        'message_type': message.message_type,
        'end_chat': True,
        'request_rating': attributes.get('request_rating', False),
        'end_chat_reason': attributes.get('end_chat_reason'),
        'end_chat_description': attributes.get('end_chat_description'),
        'shopify_output': False,
    }


async def _tell_customer(db: Session, session: SessionToAgent, message: ChatHistory) -> None:
    """Send the closing message. The close stands if it can't go: the failure
    is recorded on the message, where the inbox shows it."""
    try:
        delivery = await deliver_to_customer(db, session, _customer_payload(message),
                                             message_id=message.id, source=MessageSource.HUMAN)
    except Exception as e:
        logger.error(f"Closing message for {session.session_id} failed to send: {e}")
        delivery = DeliveryResult(ok=False, reason=NOT_SENT)
    if not delivery.ok:
        logger.warning(f"Closing message for {session.session_id} not delivered: {delivery.reason}")
        try:
            await report_delivery_failure(db, message.id, delivery)
        except Exception as e:
            logger.error(f"Could not record the unsent closing message {message.id}: {e}")


async def _announce(session: SessionToAgent) -> None:
    """The other inboxes refresh now it's stored. Best effort: the close is
    already saved, and they refetch on their own."""
    try:
        await emit_to_org_inbox('room_event', {'type': 'closed', 'session_id': str(session.session_id)},
                                session.organization_id, session.user_id)
    except Exception as e:
        logger.error(f"Could not announce the close of {session.session_id}: {e}")


async def close_by_agent(db: Session, session_id: UUID | str, user_id: UUID | str, *,
                         request_rating: bool = True) -> Optional[ChatHistory]:
    """Close a conversation the user holds and tell the customer.

    The stored closing message; None when it was already closed (nothing is
    written or sent). Raises CloseRefused when it isn't theirs to close.
    """
    user_id = as_uuid(user_id)
    session, message = _store_close(db, as_uuid(session_id), user_id, request_rating)
    if message is None:
        return None

    logger.info(f"Agent {user_id} closed chat {session.session_id}")
    # Stored, so it counts as closed whatever happens next: a failure from here
    # on must not report it open (a retry finds it closed and sends nothing)
    await _announce(session)
    await _tell_customer(db, session, message)
    return message
