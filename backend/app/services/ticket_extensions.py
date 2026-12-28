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

What an installed extension may add to tickets.

An extension subclasses TicketExtension, overrides what it needs and calls
register() when it loads (app.channels.app_hooks.load_extensions). Without one,
every method below does nothing. Everything here runs inside the caller's
transaction and must not commit.
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.logger import get_logger
from app.models.ticket import Ticket
from app.models.ticket_activity import TicketActivity
from app.services.ticket_files import TicketFile

logger = get_logger(__name__)


class TicketExtension:
    """The hooks, each a no-op until an extension overrides it."""

    def ticket_changed(self, db: Session, ticket: Ticket, origin: Optional[UUID]) -> None:
        """The ticket's status, title, resolution or the comments its customer
        sees may have changed. Called
        more than once for some changes, so compare before acting. `origin` is
        who made the change, when that wasn't this product."""

    def keeps_title(self, db: Session, ticket: Ticket) -> bool:
        """Whether AI triage must leave this ticket's title as it is."""
        return False

    def keeps_priority(self, db: Session, ticket: Ticket) -> bool:
        """Whether AI triage must leave this ticket's priority as it is."""
        return False

    def matches_search(self, organization_id: UUID, term: str) -> Optional[ColumnElement]:
        """An extra condition on Ticket for the list's search box."""
        return None

    def read_only_reason(self, db: Session, ticket: Ticket) -> Optional[str]:
        """Why the ticket can't be changed for now, or None when it can."""
        return None

    def notifies_customer(self, db: Session, ticket: Ticket) -> bool:
        """Whether this ticket's customer may be messaged at all."""
        return True

    def before_resolve(self, db: Session, ticket: Ticket, actor_type: str) -> None:
        """The ticket is about to be resolved: the last chance to set what its
        customer is sent (customer_resolution_message)."""

    def resolved_with(self, db: Session, ticket: Ticket) -> List[Ticket]:
        """Other tickets whose customers hear about this one's resolution too."""
        return []

    def resolution_files(self, db: Session, ticket: Ticket) -> List[TicketFile]:
        """The files that go with customer_resolution_message."""
        return []

    def before_reopen(self, db: Session, ticket: Ticket) -> None:
        """The ticket is about to be reopened."""

    def customer_replied(self, db: Session, ticket: Ticket, activity: TicketActivity) -> None:
        """The customer wrote on the ticket from outside the dashboard."""

    def erase(self, db: Session, ticket_ids: List[UUID]) -> List[str]:
        """Delete what the extension holds for these tickets, which are about
        to go. Returns the stored files to delete after the commit."""
        return []


_NONE = TicketExtension()
_extension: TicketExtension = _NONE


def register(extension: TicketExtension) -> None:
    global _extension
    _extension = extension


def extension() -> TicketExtension:
    return _extension


def reset() -> None:
    """Forget the extension (tests)."""
    global _extension
    _extension = _NONE


def notify_changed(db: Session, ticket: Ticket, origin: Optional[UUID] = None) -> None:
    """Tell the extension about a change, in the caller's transaction. In a
    savepoint: an extension that fails undoes only its own work, never the
    change itself."""
    if _extension is _NONE:
        return
    db.flush()
    try:
        with db.begin_nested():
            _extension.ticket_changed(db, ticket, origin)
    except Exception:
        logger.exception(f"Ticket extension failed on a change to {ticket.display_number}")
