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

A stored message that didn't reach the customer: mark it with why and what
to do, and tell every inbox that has the conversation open, whoever sent it
(the AI, a teammate, a ticket update, a hand-over notice).
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.channels.send_failures import DELIVERY_ADVICE_ATTRIBUTE
from app.core.logger import get_logger
from app.models.chat_history import ChatHistory
from app.repositories.chat import ChatRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services.agent_rooms import emit_to_org_inbox

logger = get_logger(__name__)


def message_status_payload(message_id: int, session_id, attributes: Optional[dict],
                           external_message_id: Optional[str] = None,
                           channel_status: Optional[str] = None) -> dict:
    """The inbox's message_status event for one message."""
    attributes = attributes or {}
    return {
        'session_id': str(session_id),
        'message_id': message_id,
        'external_message_id': external_message_id,
        'channel_status': channel_status,
        'delivery_status': attributes.get('delivery_status'),
        'delivery_blocked': bool(attributes.get('delivery_blocked')),
        DELIVERY_ADVICE_ATTRIBUTE: attributes.get(DELIVERY_ADVICE_ATTRIBUTE),
    }


async def emit_message_status(db: Session, payload: dict, organization_id) -> None:
    """Send a message_status event to the org's open inboxes and the agent
    handling the conversation."""
    session = SessionToAgentRepository(db).get_session(payload['session_id'])
    await emit_to_org_inbox('message_status', payload, organization_id,
                            session.user_id if session else None)


async def report_undelivered(db: Session, message: ChatHistory, reason: Optional[str], *,
                             code: Optional[str] = None, can_template: bool = False,
                             blocked: bool = False, auth_failed: bool = False) -> dict:
    """Mark the message as not delivered and update open inboxes live.
    Returns the attributes written (delivery_status, delivery_advice)."""
    written = ChatRepository(db).mark_delivery_failed(
        message.id, reason, blocked=blocked, code=code, can_template=can_template,
        auth_failed=auth_failed)
    try:
        await emit_message_status(db, message_status_payload(
            message.id, message.session_id, written,
            external_message_id=message.external_message_id,
            channel_status=message.channel_status), message.organization_id)
    except Exception as e:
        # The mark is stored: the inbox shows it on its next load
        logger.warning(f"Could not announce undelivered message {message.id}: {e}")
    return written


async def report_delivery_failure(db: Session, message_id: int, delivery) -> dict:
    """report_undelivered for a stored message, from a failed DeliveryResult."""
    message = db.query(ChatHistory).filter(ChatHistory.id == message_id).first()
    if message is None:
        return {}
    return await report_undelivered(db, message, delivery.reason, code=delivery.error_code,
                                    can_template=delivery.can_template,
                                    auth_failed=delivery.auth_failed)
