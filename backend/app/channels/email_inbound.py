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

Where one inbound email goes, however it reached us (an inbound-parse
webhook, or a hosted address): mail about the inbox itself is handled and
never answered; echoes, loops and machine mail are dropped; a reply to a
ticket notification goes on the ticket; everything else is a customer
message for the agent.
"""

import enum
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.api.webhooks.common import is_duplicate_message
from app.channels.base import InboundMessage
from app.channels.email_control import handle_control_mail
from app.channels.email_state import (
    HINT, HINT_SENDER_REWRITTEN, LAST_INBOUND_AT, forward_address, now_iso, parse_iso,
)
from app.core.config import settings
from app.core.logger import get_logger
from app.models.channels import ChannelAccount, ChannelType
from app.repositories.channels import ChannelAccountRepository
from app.services.channel_chat import process_channel_message
from app.services.ticket_email_reply import find_ticket_for_reply, record_ticket_email_reply

logger = get_logger(__name__)

# BackgroundTasks.add_task, or anything that runs fn(*args) after the response
Schedule = Callable[..., Any]

# last_inbound_at is rewritten at most this often
_LAST_INBOUND_EVERY = timedelta(minutes=5)
_FORWARD_PREFIXES = ("fw:", "fwd:")


class Outcome(str, enum.Enum):
    DELIVERED = "delivered"
    CONTROL = "control"
    DROPPED = "dropped"


def deliver(db: Session, account: ChannelAccount, inbound: InboundMessage, schedule: Schedule,
            sender_authenticated: Optional[bool] = None, auto_generated: bool = False,
            forged: bool = False) -> Outcome:
    """Route one inbound email for `account`. `sender_authenticated` is the
    receiving server's verdict that the From domain sent it (DMARC), None when
    the route can't tell; `forged` means that check failed in a way that must
    not be answered. The message itself runs later, through `schedule`."""
    if sender_authenticated is not None:
        inbound.profile = {**(inbound.profile or {}), "sender_authenticated": sender_authenticated}
    if handle_control_mail(db, account, inbound, bool(sender_authenticated), schedule):
        return Outcome.CONTROL
    if forged:
        # Never answered, and never on a ticket: the sender isn't who it says
        logger.info(f"Dropping email with a forged sender on email inbox {account.id}")
        return Outcome.DROPPED
    sender = inbound.external_user_id
    if sender == account.external_account_id:
        _note_echo(db, account, inbound)
        return Outcome.DROPPED
    if auto_generated or sender in _own_addresses(account):
        logger.info(f"Dropping machine or own mail on email inbox {account.id}")
        return Outcome.DROPPED
    # Only mail a customer could have sent shows the inbox is receiving
    _note_arrival(db, account)
    if is_duplicate_message(ChannelType.EMAIL.value, f"{account.id}:{inbound.external_message_id}"):
        return Outcome.DROPPED
    # A reply to a ticket notification belongs on the ticket, not in a chat
    # session — the customer is answering the support team.
    ticket = find_ticket_for_reply(db, account.organization_id, inbound.profile)
    if ticket is not None:
        schedule(record_ticket_email_reply, account.organization_id, ticket.id, inbound)
    else:
        schedule(process_channel_message, account.id, inbound)
    return Outcome.DELIVERED


def _own_addresses(account: ChannelAccount) -> set:
    """Addresses our own mail comes from: answering them would loop."""
    return {address.lower() for address in (forward_address(account), settings.FROM_EMAIL) if address}


def _note_arrival(db: Session, account: ChannelAccount) -> None:
    last = parse_iso((account.settings or {}).get(LAST_INBOUND_AT))
    if last is None or last < datetime.now(timezone.utc) - _LAST_INBOUND_EVERY:
        ChannelAccountRepository(db).update_settings(account, {LAST_INBOUND_AT: now_iso()})


def _note_echo(db: Session, account: ChannelAccount, inbound: InboundMessage) -> None:
    """Mail from the inbox's own address: a forward-all inbox echoing our own
    reply, or a forwarding rule that rewrites the sender to the mailbox (the
    customer is lost, so tell the user to forward another way)."""
    subject = ((inbound.profile or {}).get("subject") or "").strip().lower()
    if subject.startswith(_FORWARD_PREFIXES):
        ChannelAccountRepository(db).update_settings(account, {HINT: HINT_SENDER_REWRITTEN})
        logger.info(f"Email inbox {account.id} forwards with the sender rewritten")
    else:
        logger.info(f"Ignoring self-addressed email on {account.external_account_id}")
