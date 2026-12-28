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
"""

import json
import re
from typing import List, Optional
from uuid import UUID

from agno.tools import Toolkit

from app.services.reply_ui import TICKET_EVENT, TurnEvents
from app.core.logger import get_logger
from app.database import SessionLocal
from app.models.session_to_agent import SessionToAgent
from app.models.ticket import OPEN_TICKET_STATUSES, TICKET_NUMBER_PREFIX, Ticket, TicketPriority, TicketSource
from app.repositories.customer import CustomerRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services.ticket_matching import find_own_ticket, unresolved_tickets_from_other_chats
from app.services.widget_identity import trusts_identity_in_conversation
from app.models.ticket_activity import TicketActivityType, TicketActorType

logger = get_logger(__name__)

VALID_PRIORITIES = {p.value for p in TicketPriority}

# The AI's answer to "is this about one of the customer's open tickets?" when it isn't.
# Not "none": agno hands a tool the word none as None, the same as no answer.
NEW_ISSUE = "new"

# Loose sanity check only — a real inbox is not verified here, we just refuse
# to store obviously-not-an-email junk the model might pass.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_email(email: Optional[str]) -> Optional[str]:
    if not email:
        return None
    email = email.strip().lower()
    return email if _EMAIL_RE.match(email) else None


def _clean_name(name: Optional[str]) -> Optional[str]:
    name = (name or "").strip()
    return name or None


def _ticket_digits(ticket_number: Optional[str]) -> Optional[str]:
    """The number in "TKT-123" (or "123"); None for anything else."""
    digits = str(ticket_number or "").strip().upper().removeprefix(f"{TICKET_NUMBER_PREFIX}-")
    return digits if digits.isdecimal() else None


def _find_by_number(tickets: List[Ticket], ticket_number: Optional[str]) -> Optional[Ticket]:
    digits = _ticket_digits(ticket_number)
    return next((t for t in tickets if digits and t.ticket_number == int(digits)), None)


def _title(ticket: Ticket) -> str:
    """The title the customer's own chat gave the ticket, not one triage or the team rewrote."""
    return ticket.original_title or ticket.title


def _describe(tickets: List[Ticket]) -> List[dict]:
    """What the AI needs to recognise an issue."""
    return [{
        "ticket_id": t.display_number,
        "title": _title(t),
        "status": str(t.status),
    } for t in tickets]


def _may_be_about_another(in_chat: List[Ticket]) -> bool:
    """Whether what the customer says now may not be about the chat's own ticket."""
    return len(in_chat) > 1 or any(str(t.source) == TicketSource.FORM.value for t in in_chat)


def _still_open(tickets: List[Ticket]) -> List[Ticket]:
    return [t for t in tickets if str(t.status) in OPEN_TICKET_STATUSES]


class TicketTools(Toolkit):
    """Native ticket tools for the customer-facing chat agent — the AI-first
    replacement for JiraTools. In a session with one ticket, a second
    create_ticket call appends the new details as an activity instead of
    opening a duplicate. A session with several or with one the visitor sent as
    a form (it may be about something else), and a new session of a customer
    with unresolved tickets, get another only once the AI says the issue is a
    different one.
    """

    def __init__(self, agent_id: str, org_id: str, session_id: str):
        super().__init__(name="ticket_tools")
        self.agent_id = agent_id
        self.org_id = org_id
        self.session_id = session_id
        # What this turn's tools did, for a chat that shows more than text (reply_ui.py)
        self.turn_events: Optional[TurnEvents] = None
        # This turn, the AI was already asked which open ticket the issue is
        self._asked_which_ticket = False

        self.register(self.create_ticket)
        self.register(self.get_ticket_status)
        self.register(self.check_existing_ticket)

    def create_ticket(
        self,
        summary: str,
        description: str,
        priority: Optional[str] = "medium",
        customer_email: Optional[str] = None,
        customer_name: Optional[str] = None,
        same_issue_as: Optional[str] = None,
    ) -> str:
        """
        Create a support ticket for the current conversation, or add the new
        details to the session's existing ticket. Use this when the customer
        reports a technical issue you cannot resolve from the knowledge base —
        the ticket is investigated by the support team's AI and humans.

        Always pass the customer's account email and registered name when you
        know them (ask the customer first if they haven't been shared) — the
        support AI uses them to look the customer up in the connected systems,
        and without a real email it cannot analyse the customer's own records.

        Args:
            summary (str): Short title of the issue.
            description (str): Detailed description: what happens, error
                messages, customer impact, and anything needed to reproduce.
            priority (str, optional): urgent, high, medium or low. Defaults to
                "medium".
            customer_email (str, optional): The customer's account email, as
                they gave it. Used to correlate them in the support systems.
            customer_name (str, optional): The customer's registered name.
            same_issue_as (str, optional): Only when check_existing_ticket lists
                open_tickets: the ticket number (like "TKT-123")
                of the one about this same issue, even if worded differently or
                an update to it, so the details are added there. "new" if this
                is a different issue.

        Returns:
            str: JSON string with the ticket number and status.
        """
        try:
            from app.services.ticket import TicketService

            priority_value = (priority or "medium").lower()
            if priority_value not in VALID_PRIORITIES:
                priority_value = TicketPriority.MEDIUM.value

            email = _clean_email(customer_email)
            name = _clean_name(customer_name)

            with SessionLocal() as db:
                service = TicketService(db)
                session_uuid = UUID(str(self.session_id))
                conversation = SessionToAgentRepository(db).get_session(session_uuid)
                customer = (
                    CustomerRepository(db).get_by_id(conversation.customer_id)
                    if conversation is not None and conversation.customer_id else None
                )
                trusted = trusts_identity_in_conversation(db, customer, conversation)
                if trusted:
                    # Enrich the (usually anonymous) widget customer with the
                    # identity the customer stated in chat, so the ticket — and
                    # the investigator's DB correlation — carry a real email +
                    # name instead of the …@noemail.com placeholder.
                    self._capture_customer_identity(db, conversation, email, name)
                    if customer.external_id:
                        # Signed in by the business's own id: the ticket is
                        # theirs, whoever has the address they typed.
                        email = None
                else:
                    # A visitor who only typed a customer's email is not them:
                    # the ticket carries no customer, so the investigator has no
                    # one's records to look up or quote back into this chat.
                    email = name = None
                in_chat = service.repo.in_session(session_uuid)
                existing = (_find_by_number(in_chat, same_issue_as) if _may_be_about_another(in_chat)
                            else next(iter(in_chat), None))
                if existing is not None:
                    service._add_activity(
                        existing,
                        TicketActivityType.CUSTOMER_REPLIED,
                        actor_type=TicketActorType.AI,
                        body=f"Additional details from the conversation:\n{description}",
                    )
                    db.commit()
                    self._show_ticket(existing.display_number, str(existing.status))
                    return json.dumps({
                        "success": True,
                        "updated": True,
                        "ticket_id": existing.display_number,
                        "status": str(existing.status),
                        "message": (
                            f"Ticket {existing.display_number} already exists for this "
                            "conversation — the new details were added to it."
                        ),
                    })

                other_chats = unresolved_tickets_from_other_chats(db, conversation)
                same = _find_by_number(other_chats, same_issue_as)
                if same is not None:
                    service.continue_in_session(same, conversation, description)
                    db.commit()
                    self._show_ticket(same.display_number, str(same.status))
                    return json.dumps({
                        "success": True,
                        "updated": True,
                        "ticket_id": same.display_number,
                        "status": str(same.status),
                        "message": (
                            f"The new details were added to the customer's existing ticket "
                            f"{same.display_number}."
                        ),
                    })
                open_tickets = _still_open(in_chat) + other_chats
                if open_tickets and self._must_ask_which_ticket(same_issue_as):
                    return json.dumps({
                        "success": False,
                        "open_tickets": _describe(open_tickets),
                        "message": (
                            "No ticket created yet: this customer already has unresolved "
                            "tickets. Call create_ticket again "
                            "with same_issue_as set to the number of the one about this same "
                            f'issue, or to "{NEW_ISSUE}" if this is a different issue.'
                        ),
                    })

                ticket, _duplicates = service.create_ticket(
                    organization_id=UUID(str(self.org_id)),
                    title=summary[:500],
                    description=description,
                    priority=priority_value,
                    source=TicketSource.CHAT_AI,
                    session_id=session_uuid,
                    agent_id=UUID(str(self.agent_id)),
                    customer_email=email,
                    customer_name=name,
                    link_session_customer=trusted,
                )
                db.commit()
                db.refresh(ticket)
                ticket_number = ticket.display_number
                status = str(ticket.status)
                self._show_ticket(ticket_number, status)

            # The acknowledgment message is sent by the chat agent itself in
            # its reply, so no separate customer notification here.
            return json.dumps({
                "success": True,
                "updated": False,
                "ticket_id": ticket_number,
                "status": status,
                "message": f"Ticket {ticket_number} created. The team's AI will start investigating.",
            })
        except Exception as e:
            logger.error(f"create_ticket failed for session {self.session_id}: {e}")
            return json.dumps({"success": False, "message": "Failed to create the ticket."})

    def _capture_customer_identity(
        self, db, conversation: SessionToAgent, email: Optional[str], name: Optional[str]
    ) -> None:
        """Fold a stated email/name onto the conversation's customer record in place.

        Widget visitors are anonymous (`…@noemail.com`, no name); the customer
        naming their real account in chat is the only identity the investigator
        gets. update_contact only overwrites a placeholder email and never
        clobbers a real one or a channel identity key. Only for a conversation
        trusted to speak for its customer (see create_ticket).
        """
        if not email and not name:
            return
        try:
            CustomerRepository(db).update_contact(
                conversation.customer_id, email=email, full_name=name
            )
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(
                f"Failed to capture customer identity for session {conversation.session_id}: {e}"
            )

    def _must_ask_which_ticket(self, same_issue_as: Optional[str]) -> bool:
        """Whether the AI still has to say if this is one of the customer's open
        tickets. Asked once a turn: a model that can't answer opens a duplicate
        rather than losing the report."""
        if (same_issue_as or "").strip().lower() == NEW_ISSUE or self._asked_which_ticket:
            return False
        self._asked_which_ticket = True
        return True

    def _show_ticket(self, number: str, status: str) -> None:
        if self.turn_events is not None:
            self.turn_events.add(TICKET_EVENT, {'number': number, 'status': status})

    def get_ticket_status(self, ticket_number: Optional[str] = None) -> str:
        """
        Get the current status of one of this customer's tickets. Without a
        ticket number, returns the status of this conversation's ticket, or of
        each when it has several.

        Args:
            ticket_number (str, optional): Ticket number like "TKT-123".

        Returns:
            str: JSON string with the ticket status and priority.
        """
        try:
            from app.repositories.ticket import TicketRepository

            with SessionLocal() as db:
                session_uuid = UUID(str(self.session_id))
                in_chat = TicketRepository(db).in_session(session_uuid)
                if len(in_chat) > 1 and not ticket_number:
                    for each in reversed(in_chat):
                        self._show_ticket(each.display_number, str(each.status))
                    return json.dumps({"exists": True, "tickets": _describe(in_chat)})
                ticket = in_chat[0] if in_chat else None
                if ticket_number:
                    digits = _ticket_digits(ticket_number)
                    conversation = SessionToAgentRepository(db).get_session(session_uuid)
                    ticket = find_own_ticket(db, conversation, int(digits)) if digits else None
                if ticket is None or str(ticket.organization_id) != str(self.org_id):
                    return json.dumps({"exists": False, "message": "No such ticket among this customer's own."})
                # A card only for this conversation's own tickets
                if any(own.id == ticket.id for own in in_chat):
                    self._show_ticket(ticket.display_number, str(ticket.status))
                return json.dumps({
                    "exists": True,
                    "ticket_id": ticket.display_number,
                    "status": str(ticket.status),
                    "priority": str(ticket.priority),
                    "title": _title(ticket),
                })
        except Exception as e:
            logger.error(f"get_ticket_status failed: {e}")
            return json.dumps({"exists": False, "message": "Could not look up the ticket."})

    def check_existing_ticket(self) -> str:
        """
        Check whether this conversation already has a ticket, and whether the
        customer has unresolved tickets from earlier conversations. Always call
        this before creating a ticket.

        Returns:
            str: JSON string with "exists" and the ticket number if present;
                otherwise "open_tickets", the customer's unresolved tickets.
                A conversation with several, or with one sent as a form, has
                them all in "tickets", and the unresolved ones in "open_tickets".
        """
        try:
            from app.repositories.ticket import TicketRepository

            with SessionLocal() as db:
                session_uuid = UUID(str(self.session_id))
                in_chat = TicketRepository(db).in_session(session_uuid)
                if not in_chat:
                    conversation = SessionToAgentRepository(db).get_session(session_uuid)
                    open_tickets = unresolved_tickets_from_other_chats(db, conversation)
                    return json.dumps({"exists": False, "open_tickets": _describe(open_tickets)})
                # Always this conversation's own ticket; after an overflow retry this
                # is how a ticket made in the failed attempt still gets its card.
                for each in reversed(in_chat):
                    self._show_ticket(each.display_number, str(each.status))
                newest = in_chat[0]
                found = {
                    "exists": True,
                    "ticket_id": newest.display_number,
                    "status": str(newest.status),
                }
                if _may_be_about_another(in_chat):
                    found["tickets"] = _describe(in_chat)
                    found["open_tickets"] = _describe(_still_open(in_chat))
                return json.dumps(found)
        except Exception as e:
            logger.error(f"check_existing_ticket failed: {e}")
            return json.dumps({"exists": False})
