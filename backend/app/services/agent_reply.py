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

A person's reply from the inbox: stored, then sent to the customer.

The inbox gives each reply an id of its own (client_id) and shows it sent only
once this has stored it. When the inbox doesn't hear back it offers Retry with
the same id: a reply that did arrive the first time is found by that id and
returned as it is, so it is stored and sent once (a unique index on
(session_id, client_id) settles two attempts racing each other).
"""

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.channels.constants import MessageSource
from app.channels.send_failures import DELIVERY_ADVICE_ATTRIBUTE
from app.core.logger import get_logger
from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.agent import AgentRepository
from app.services.delivery_failures import report_delivery_failure
from app.services.file_storage import delete_upload, resolve_public_url
from app.services.file_upload_service import FileUploadService
from app.services.message_delivery import DeliveryResult, deliver_to_customer
from app.utils.sanitize import sanitize_message
from app.utils.uuids import as_uuid

logger = get_logger(__name__)

NOT_THE_HOLDER = "Only the person handling this chat can reply"
CHAT_CLOSED = "This chat is closed. Reopen it to reply."
UNSAFE_CONTENT = "Your message contains unsafe content and cannot be sent."
NOTHING_TO_SEND = "Write a reply or attach a file"
NOT_SENT = "The reply could not be sent."
NOT_DELIVERED = "Message saved but could not be delivered to the customer."


@dataclass
class ReplyRefused(Exception):
    status_code: int
    detail: str


@dataclass
class AgentReply:
    """The stored reply, and what happened when it was sent."""
    message: ChatHistory
    # Stored earlier under the same client_id: nothing was stored or sent now
    duplicate: bool = False
    # Stored but it didn't reach the customer: why, and the fix
    delivery_error: Optional[str] = None
    # A WhatsApp template would reopen the conversation
    can_template: bool = False


def _stored(db: Session, session_id: UUID, client_id: Optional[str]) -> Optional[ChatHistory]:
    """The reply this conversation already has under that id."""
    if not client_id:
        return None
    return (db.query(ChatHistory)
            .filter(ChatHistory.session_id == session_id, ChatHistory.client_id == client_id)
            .first())


def _refusal(session: SessionToAgent, user_id: UUID) -> Optional[ReplyRefused]:
    if session.user_id is None or str(session.user_id) != str(user_id):
        return ReplyRefused(403, NOT_THE_HOLDER)
    if session.status == SessionStatus.CLOSED:
        return ReplyRefused(409, CHAT_CLOSED)
    return None


def _clean_text(text: Optional[str]) -> str:
    cleaned = sanitize_message(text or '') or ''
    # Stripped to nothing though it said something: it was all markup
    if text and text.strip() and not cleaned.strip():
        raise ReplyRefused(422, UNSAFE_CONTENT)
    return cleaned


async def _upload(db: Session, session: SessionToAgent, user_id: UUID, files: list[dict]) -> list[dict]:
    """Store the attached files; a file the agent may not send is refused."""
    if not files:
        return []
    agent = AgentRepository(db).get_agent(session.agent_id) if session.agent_id else None
    allowed_types = FileUploadService.get_allowed_types_for_agent(
        agent.allowed_attachment_types if agent else None)
    uploaded: list[dict] = []
    try:
        for file_data in files:
            try:
                uploaded.append(await FileUploadService.upload_file(
                    file_data=file_data, org_id=str(session.organization_id),
                    user_id=str(user_id), allowed_types=allowed_types))
            except ValueError as invalid:
                raise ReplyRefused(422, str(invalid))
            except Exception as e:
                logger.error(f"Error uploading file: {e}")
                raise ReplyRefused(500, f"Failed to upload file: {file_data.get('filename') or 'unknown'}")
    except ReplyRefused:
        await _discard(uploaded)
        raise
    return uploaded


async def _discard(uploaded: list[dict]) -> None:
    for file_info in uploaded:
        await delete_upload(file_info['file_url'])


def _store(db: Session, session: SessionToAgent, user_id: UUID, text: str,
           client_id: Optional[str], uploaded: list[dict]) -> Optional[ChatHistory]:
    """The reply and its files in one transaction; None when another attempt
    with the same client_id stored it first."""
    message = ChatHistory(
        message=text,
        message_type="agent",
        session_id=session.session_id,
        organization_id=session.organization_id,
        agent_id=session.agent_id,
        customer_id=session.customer_id,
        user_id=user_id,
        client_id=client_id,
        attributes={},
    )
    try:
        db.add(message)
        db.flush()
        for file_info in uploaded:
            db.add(FileAttachment(
                file_url=file_info['file_url'],
                filename=file_info['filename'],
                content_type=file_info['content_type'],
                file_size=file_info['size'],
                chat_history_id=message.id,
                organization_id=session.organization_id,
                uploaded_by_user_id=user_id,
            ))
        db.commit()
    except IntegrityError:
        db.rollback()
        if _stored(db, session.session_id, client_id) is None:
            raise
        return None
    except Exception:
        db.rollback()
        raise
    db.refresh(message)
    return message


async def _customer_payload(message: ChatHistory, text: str, uploaded: list[dict]) -> dict:
    """The reply as the widget and channel senders take it."""
    payload = {
        'message': text,
        # The widget finds the message by it when it's edited
        'message_id': message.id,
        'type': 'agent_message',
        'message_type': 'agent',
        'end_chat': False,
        'request_rating': False,
        'end_chat_reason': None,
        'end_chat_description': None,
        'shopify_output': False,
    }
    if uploaded:
        payload['attachments'] = [
            {
                'filename': file_info['filename'],
                'file_url': await resolve_public_url(file_info['file_url']),
                'content_type': file_info['content_type'],
                'file_size': file_info['size'],
            }
            for file_info in uploaded
        ]
    return payload


async def _send(db: Session, session: SessionToAgent, message: ChatHistory, payload: dict) -> AgentReply:
    """Send it. The reply stands if it can't go: the failure is recorded on
    the message, where the inbox shows it."""
    try:
        delivery = await deliver_to_customer(db, session, payload, message_id=message.id,
                                             source=MessageSource.HUMAN)
    except Exception as e:
        logger.error(f"Reply {message.id} in {session.session_id} failed to send: {e}")
        delivery = DeliveryResult(ok=False, reason=NOT_SENT)
    if delivery.ok:
        return AgentReply(message)

    written = await report_delivery_failure(db, message.id, delivery)
    db.refresh(message)
    advice = written.get(DELIVERY_ADVICE_ATTRIBUTE) or {}
    return AgentReply(
        message,
        delivery_error=' '.join(filter(None, (advice.get('reason'), advice.get('fix')))) or NOT_DELIVERED,
        can_template=delivery.can_template,
    )


async def send_agent_reply(db: Session, session: SessionToAgent, user_id: UUID | str,
                           text: Optional[str], client_id: Optional[str] = None,
                           files: Optional[list[dict]] = None) -> AgentReply:
    """Store a reply from the person holding the chat, then send it.

    A reply already stored under client_id comes back as it is (duplicate),
    with nothing stored or sent again. Raises ReplyRefused when it can't be
    sent: not theirs, closed, unsafe, empty or a file that isn't allowed.
    """
    user_id = as_uuid(user_id)
    earlier = _stored(db, session.session_id, client_id)
    if earlier is not None:
        return AgentReply(earlier, duplicate=True)

    refused = _refusal(session, user_id)
    if refused:
        raise refused
    cleaned = _clean_text(text)
    if not cleaned.strip() and not files:
        raise ReplyRefused(422, NOTHING_TO_SEND)

    uploaded = await _upload(db, session, user_id, files or [])
    message = _store(db, session, user_id, cleaned, client_id, uploaded)
    if message is None:
        # The same reply, sent twice at once: the other attempt has it
        await _discard(uploaded)
        return AgentReply(_stored(db, session.session_id, client_id), duplicate=True)

    # What the agent wrote goes out live, as it always has; the stored copy is
    # the sanitized one
    return await _send(db, session, message, await _customer_payload(message, text or '', uploaded))
