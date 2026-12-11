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

Which of a customer's tickets a new conversation may know about, so the AI adds
to one instead of opening a duplicate.

Told to the wrong person this gives away someone's tickets, so it goes by the
conversation's own customer record, and only where the conversation is known to
be theirs. Never by an email or name the visitor typed.
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.channels import get_adapter
from app.channels.constants import is_widget_channel
from app.models.session_to_agent import SessionToAgent
from app.models.ticket import Ticket
from app.repositories.channels import ChannelConversationRepository
from app.repositories.customer import CustomerRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.repositories.ticket import TicketRepository
from app.services.widget_identity import trusts_identity_in_conversation

# Enough for the AI to recognise the issue, without filling its context
MAX_TICKETS = 10


def unresolved_tickets_from_other_chats(db: Session, conversation: Optional[SessionToAgent]) -> List[Ticket]:
    """The unresolved tickets the customer in `conversation` opened in other
    chats, newest first. Empty unless the conversation is provably theirs."""
    if conversation is None or not conversation.customer_id:
        return []
    customer = CustomerRepository(db).get_by_id(conversation.customer_id)
    if not trusts_identity_in_conversation(db, customer, conversation):
        return []
    if not _one_person_only(db, conversation):
        return []
    repo = TicketRepository(db)
    return [ticket for ticket in repo.unresolved_from_other_chats(conversation, MAX_TICKETS)
            if all(_one_person_only_session(db, sid) for sid in repo.get_session_ids(ticket.id))]


def _one_person_only_session(db: Session, session_id: UUID) -> bool:
    conversation = SessionToAgentRepository(db).get_session(session_id)
    return conversation is not None and _one_person_only(db, conversation)


def _one_person_only(db: Session, conversation: SessionToAgent) -> bool:
    """False where several people may write as this customer (a group, a Slack
    channel thread) or the sender's address can be made up (email)."""
    if is_widget_channel(conversation.channel):
        return True
    adapter = get_adapter(conversation.channel)
    channel_conversation = ChannelConversationRepository(db).get_by_session(conversation.session_id)
    return bool(adapter and channel_conversation and adapter.one_person_only(channel_conversation))
