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

Customer-identity capture on native ticket creation: the email/name the
customer states in chat must be validated, folded onto the (usually anonymous)
customer, and surfaced to the investigator — the …@noemail.com placeholder must
never be presented as a real identity.
"""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import json

import pytest

from app.models.customer import Customer
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.models.ticket import Ticket
from app.models.ticket_activity import TicketActivityType
from app.repositories.ticket import TicketActivityRepository
from app.services.reply_ui import TICKET_EVENT, TurnEvents
from app.services.ticket import TicketService
from app.tools.ticket_toolkit import TicketTools, _clean_email, _clean_name


class TestCleanEmail:
    def test_normalizes_and_lowercases(self):
        assert _clean_email("  Admin@ChatterMate.Chat ") == "admin@chattermate.chat"

    def test_rejects_junk(self):
        for bad in (None, "", "not-an-email", "no@domain", "@no-local.com", "a b@c.com"):
            assert _clean_email(bad) is None


class TestCleanName:
    def test_trims(self):
        assert _clean_name("  Arun  ") == "Arun"

    def test_empty_is_none(self):
        assert _clean_name(None) is None
        assert _clean_name("   ") is None


class TestCustomerIdentitySection:
    """The worker's trusted identity block fed to the investigator."""

    def _section(self, **customer_fields):
        from app.workers.ticket_investigator import _customer_identity_section

        fields = {"full_name": None, "email": None, "phone": None, "meta_data": None, "external_id": None}
        fields.update(customer_fields)
        customer = SimpleNamespace(**fields)
        ticket = SimpleNamespace(customer=customer)
        return _customer_identity_section(ticket)

    def test_none_without_customer(self):
        from app.workers.ticket_investigator import _customer_identity_section

        assert _customer_identity_section(SimpleNamespace(customer=None)) is None

    def test_real_identity_included(self):
        section = self._section(
            full_name="Arun Kumar", email="admin@chattermate.chat", phone="+441234567890"
        )
        assert section is not None
        assert "admin@chattermate.chat" in section
        assert "Arun Kumar" in section
        assert "+441234567890" in section

    def test_placeholder_email_omitted(self):
        # Anonymous widget visitor with no real identity -> no section at all.
        assert self._section(email="1784547346351@noemail.com") is None

    def test_the_businesss_own_id_is_included(self):
        section = self._section(email="1784547346351@noemail.com", external_id="emp-0042")
        assert "emp-0042" in section
        assert "noemail.com" not in section

    def test_placeholder_email_but_real_name_keeps_name_only(self):
        section = self._section(
            full_name="Arun", email="1784547346351@noemail.com"
        )
        assert section is not None
        assert "Arun" in section
        assert "noemail.com" not in section

    def test_meta_data_identifiers_included(self):
        section = self._section(
            full_name="Arun", meta_data={"account_id": "acc_991", "plan": "pro"}
        )
        assert "acc_991" in section



@pytest.fixture
def ticket_tools_db(db):
    """TicketTools opens its own SessionLocal; hand it the test database."""
    with patch("app.tools.ticket_toolkit.SessionLocal", return_value=nullcontext(db)), \
         patch("app.services.ticket.embed_ticket_text", return_value=None):
        yield db


class _ChatTicket:
    """A conversation, and the ticket the AI opens from it."""

    def _conversation(self, db, org_id, agent_id, session_key, customer_key, email=None, name=None):
        customer = Customer(email=email or f"{uuid4().hex}@noemail.com", full_name=name,
                            organization_id=org_id, conversation_key=customer_key)
        db.add(customer); db.commit(); db.refresh(customer)
        session = SessionToAgent(session_id=uuid4(), customer_id=customer.id, agent_id=agent_id,
                                 organization_id=org_id, status=SessionStatus.OPEN,
                                 conversation_key=session_key)
        db.add(session); db.commit()
        return customer, session

    def _create(self, db, org_id, agent_id, session, **identity) -> Ticket:
        TicketTools(str(agent_id), str(org_id), str(session.session_id)).create_ticket(
            summary="Login fails", description="Every attempt errors.", **identity)
        return db.query(Ticket).filter(Ticket.organization_id == org_id).order_by(Ticket.created_at.desc()).first()


class TestCreateTicketIdentity(_ChatTicket):
    """A ticket only carries the identity of a customer the conversation belongs to:
    a visitor bound to a customer by an email they typed must not hand the
    investigator that customer's records."""

    def test_the_customers_own_conversation_names_them(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        customer, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_name="Own Name")

        db.refresh(customer)
        assert ticket.customer_id == customer.id
        assert customer.full_name == "Own Name"

    @pytest.mark.parametrize("known_already", [True, False])
    def test_a_person_signed_in_by_id_keeps_their_ticket_whatever_email_they_type(
            self, ticket_tools_db, test_organization_id, test_agent, known_already):
        db = ticket_tools_db
        if known_already:
            db.add(Customer(email="other@acme.com", organization_id=test_organization_id)); db.commit()
        customer, session = self._conversation(db, test_organization_id, test_agent.id, None, None)
        customer.external_id, customer.is_authenticated = "42", True
        db.commit()

        ticket = self._create(db, test_organization_id, test_agent.id, session,
                              customer_email="other@acme.com", customer_name="Mei Chen")

        db.refresh(customer)
        assert ticket.customer_id == customer.id
        assert customer.full_name == "Mei Chen"
        assert db.query(Customer).filter(Customer.email == "other@acme.com").count() == int(known_already)

    def test_an_email_that_is_someone_elses_does_not_move_the_ticket(
            self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        other = Customer(email="other@acme.com", organization_id=test_organization_id)
        db.add(other); db.commit()
        visitor, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")

        assert ticket.customer_id == visitor.id

    def test_an_email_nobody_has_becomes_the_visitors_own(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        visitor, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="mine@acme.com")

        db.refresh(visitor)
        assert ticket.customer_id == visitor.id
        assert visitor.email == "mine@acme.com"

    def test_a_claimed_customer_is_left_off_the_ticket(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        victim, session = self._conversation(db, test_organization_id, test_agent.id, "browser-b", "browser-a",
                                             email="victim@acme.com", name="Victim")

        ticket = self._create(db, test_organization_id, test_agent.id, session,
                              customer_email="victim@acme.com", customer_name="Someone Else")

        db.refresh(victim)
        assert ticket.customer_id is None
        assert victim.full_name == "Victim"

    def test_a_typed_email_never_resolves_to_another_customer(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        other = Customer(email="other@acme.com", organization_id=test_organization_id)
        db.add(other); db.commit()
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-b", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")

        assert ticket.customer_id is None


class TestUnconfirmedEmail(_ChatTicket):
    """An email that isn't the ticket's customer's own is noted for the team, who
    can link that customer once they know it is them."""

    def _notes(self, db, ticket) -> list:
        return [activity for activity in TicketActivityRepository(db).list_for_ticket(ticket.id)
                if activity.activity_type == TicketActivityType.CUSTOMER_EMAIL_GIVEN.value]

    def _emails(self, db, ticket) -> list:
        return [note.activity_metadata["email"] for note in self._notes(db, ticket)]

    @pytest.fixture
    def someone_else(self, ticket_tools_db, test_organization_id):
        other = Customer(email="other@acme.com", organization_id=test_organization_id)
        ticket_tools_db.add(other); ticket_tools_db.commit()
        return other

    # The visitor's own chat, and one that may not speak for its customer
    @pytest.mark.parametrize("customer_key", ["browser-a", "browser-b"])
    def test_someone_elses_email_is_noted_for_the_team_only(
            self, ticket_tools_db, test_organization_id, test_agent, someone_else, customer_key):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", customer_key)

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="Other@Acme.com")

        [note] = self._notes(db, ticket)
        assert note.activity_metadata == {"email": "other@acme.com"}
        assert "other@acme.com" in note.body and note.is_internal

    def test_the_note_comes_after_the_ticket_was_created(
            self, ticket_tools_db, test_organization_id, test_agent, someone_else):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")

        # Saved together, yet each with its own time: the feed is ordered by it
        times = [activity.created_at for activity in TicketActivityRepository(db).list_for_ticket(ticket.id)]
        assert len(times) == len(set(times)) == 2
        assert self._notes(db, ticket)[0].created_at == max(times)

    def test_their_own_email_is_not_noted(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="mine@acme.com")

        assert self._notes(db, ticket) == []

    def test_no_email_or_junk_is_not_noted(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")

        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="not-an-email")

        assert self._notes(db, ticket) == []

    def test_an_email_given_later_is_noted_once_on_the_open_ticket(
            self, ticket_tools_db, test_organization_id, test_agent, someone_else):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")
        ticket = self._create(db, test_organization_id, test_agent.id, session)
        assert self._notes(db, ticket) == []

        for _ in range(2):
            self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")

        assert self._emails(db, ticket) == ["other@acme.com"]

    def test_nothing_more_to_note_once_the_team_links_them(
            self, ticket_tools_db, test_organization_id, test_agent, someone_else):
        db = ticket_tools_db
        _, session = self._conversation(db, test_organization_id, test_agent.id, "browser-a", "browser-a")
        ticket = self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")
        TicketService(db).set_customer(ticket, "other@acme.com")
        db.commit()

        self._create(db, test_organization_id, test_agent.id, session, customer_email="other@acme.com")

        assert ticket.customer_id == someone_else.id
        assert self._emails(db, ticket) == ["other@acme.com"]


class TestTicketCards:
    """The redesign's ticket card: for this conversation's own ticket only."""

    def _session(self, db, org_id, agent_id):
        customer = Customer(email=f"{uuid4().hex}@example.com", organization_id=org_id, conversation_key="k")
        db.add(customer); db.commit(); db.refresh(customer)
        session = SessionToAgent(session_id=uuid4(), customer_id=customer.id, agent_id=agent_id,
                                 organization_id=org_id, status=SessionStatus.OPEN, conversation_key="k")
        db.add(session); db.commit()
        return session

    def _tools(self, org_id, agent_id, session):
        tools = TicketTools(str(agent_id), str(org_id), str(session.session_id))
        tools.turn_events = TurnEvents()
        return tools

    def test_creating_a_ticket_records_it(self, ticket_tools_db, test_organization_id, test_agent):
        session = self._session(ticket_tools_db, test_organization_id, test_agent.id)
        tools = self._tools(test_organization_id, test_agent.id, session)
        tools.create_ticket(summary="Login fails", description="Every attempt errors.")
        [event] = tools.turn_events.of(TICKET_EVENT)
        assert event["number"].startswith("TKT-") and event["status"]
        # The ticket's words stay out of what the chat UI draws
        assert "Login fails" not in repr(event)

    def test_another_customers_ticket_is_not_recorded(self, ticket_tools_db, test_organization_id, test_agent):
        db = ticket_tools_db
        theirs = self._session(db, test_organization_id, test_agent.id)
        mine = self._session(db, test_organization_id, test_agent.id)
        TicketTools(str(test_agent.id), str(test_organization_id), str(theirs.session_id)).create_ticket(
            summary="Their problem", description="Private.")
        from app.repositories.ticket import TicketRepository
        number = TicketRepository(db).get_by_session(theirs.session_id).display_number
        tools = self._tools(test_organization_id, test_agent.id, mine)
        result = json.loads(tools.get_ticket_status(number))
        assert result["exists"] is False and tools.turn_events.all() == []

    def test_asking_after_its_own_ticket_records_it(self, ticket_tools_db, test_organization_id, test_agent):
        session = self._session(ticket_tools_db, test_organization_id, test_agent.id)
        TicketTools(str(test_agent.id), str(test_organization_id), str(session.session_id)).create_ticket(
            summary="Login fails", description="Every attempt errors.")
        tools = self._tools(test_organization_id, test_agent.id, session)
        tools.get_ticket_status()
        assert [kind for kind, _ in tools.turn_events.all()] == [TICKET_EVENT]
