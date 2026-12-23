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

A visitor who starts a new chat about an issue they already have an unresolved
ticket for gets that ticket updated, not a second one - and never anyone else's.
"""

import json
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.channels import ChannelAccount, ChannelConversation
from app.models.chat_history import ChatHistory
from app.models.customer import Customer
from app.models.investigation import InvestigationRun
from app.models.organization import Organization
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.models.ticket import Ticket, TicketSession, TicketSource, TicketStatus
from app.models.ticket_activity import TicketActivity, TicketActivityType
from app.repositories.ticket import TicketSettingsRepository
from app.services.reply_ui import TICKET_EVENT, TurnEvents
from app.services.ticket import TicketService
from app.tools.ticket_toolkit import NEW_ISSUE, TicketTools
from app.workers.ticket_investigator import _linked_transcript

BROWSER = "browser-a"


class World:
    """Chats and tickets in the test organization, the way the widget makes them."""

    def __init__(self, db, org_id, agent_id):
        self.db, self.org_id, self.agent_id = db, org_id, agent_id

    def customer(self, key=BROWSER, email=None, org_id=None, **fields) -> Customer:
        customer = Customer(email=email or f"{uuid4().hex}@noemail.com", conversation_key=key,
                            organization_id=org_id or self.org_id, **fields)
        self.db.add(customer)
        self.db.commit()
        return customer

    def chat(self, customer, key=BROWSER, channel="web", org_id=None) -> SessionToAgent:
        session = SessionToAgent(session_id=uuid4(), customer_id=customer.id, agent_id=self.agent_id,
                                 organization_id=org_id or customer.organization_id, channel=channel,
                                 status=SessionStatus.OPEN, conversation_key=key)
        self.db.add(session)
        self.db.commit()
        return session

    def says(self, chat, message) -> None:
        self.db.add(ChatHistory(session_id=chat.session_id, organization_id=chat.organization_id,
                                customer_id=chat.customer_id, message=message, message_type="user"))
        self.db.commit()

    def tools(self, chat) -> TicketTools:
        tools = TicketTools(str(self.agent_id), str(chat.organization_id), str(chat.session_id))
        tools.turn_events = TurnEvents()
        return tools

    def report(self, chat, summary="Login fails", description="Every attempt errors.", **extra) -> dict:
        """The AI files what the customer said in `chat`."""
        return json.loads(self.tools(chat).create_ticket(summary=summary, description=description, **extra))

    def open_tickets(self, chat) -> list:
        """What the AI is told of the customer's other tickets in `chat`."""
        return json.loads(self.tools(chat).check_existing_ticket()).get("open_tickets")

    def status(self, chat, number) -> dict:
        """What the AI learns when asked about a ticket by its number in `chat`."""
        return json.loads(self.tools(chat).get_ticket_status(number))

    def tickets(self) -> list:
        self.db.expire_all()
        return self.db.query(Ticket).order_by(Ticket.ticket_number).all()

    def set_status(self, number, status) -> Ticket:
        ticket = next(t for t in self.tickets() if t.display_number == number)
        ticket.status = status.value
        self.db.commit()
        return ticket


@pytest.fixture
def world(db, test_organization_id, test_agent):
    with patch("app.tools.ticket_toolkit.SessionLocal", return_value=nullcontext(db)), \
         patch("app.services.ticket.embed_ticket_text", return_value=None):
        yield World(db, test_organization_id, test_agent.id)


class TestSameIssueInANewChat:
    def test_a_second_ticket_is_not_opened_before_the_ai_rules_out_the_first(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))

        # Nothing here an older build doesn't accept: this is the reported bug
        result = world.report(world.chat(visitor), "Cannot sign in", "Still failing today.")

        assert len(world.tickets()) == 1
        assert result["success"] is False
        assert result["open_tickets"] == [
            {"ticket_id": first["ticket_id"], "title": "Login fails", "status": "open"}]

    def test_the_new_details_go_on_the_first_ticket(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        chat = world.chat(visitor)

        result = world.report(chat, "Cannot sign in", "Now with error 500.", same_issue_as=first["ticket_id"])

        [ticket] = world.tickets()
        assert result["success"] and result["updated"] and result["ticket_id"] == first["ticket_id"]
        [update] = [a for a in ticket.activities if a.activity_type == TicketActivityType.CUSTOMER_REPLIED.value]
        assert "Now with error 500." in update.body

    def test_the_new_chat_is_linked_and_owns_the_ticket_from_then_on(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        chat = world.chat(visitor)
        world.report(chat, same_issue_as=first["ticket_id"])

        linked = {s.session_id for s in world.db.query(TicketSession).all()}
        world.db.refresh(chat)
        assert chat.session_id in linked and len(linked) == 2
        assert chat.ticket_id == first["ticket_id"]
        # Within the chat it is now like any other: no question, no new ticket
        again = world.report(chat, description="One more thing.")
        status = json.loads(world.tools(chat).get_ticket_status())
        assert again["updated"] and len(world.tickets()) == 1
        assert status["ticket_id"] == first["ticket_id"]

    def test_the_card_shows_the_first_ticket_once_it_is_updated(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        tools = world.tools(world.chat(visitor))

        tools.create_ticket(summary="Same", description="Same.")
        assert tools.turn_events.all() == []
        tools.create_ticket(summary="Same", description="Same.", same_issue_as=first["ticket_id"])
        [event] = tools.turn_events.of(TICKET_EVENT)
        assert event["number"] == first["ticket_id"]

    def test_any_number_of_new_chats_share_one_ticket(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        for _ in range(3):
            world.report(world.chat(visitor), same_issue_as=first["ticket_id"])
        assert len(world.tickets()) == 1

    def test_the_customer_hears_about_it_in_the_chat_they_raised_it_in_last(self, world):
        visitor = world.customer()
        first_chat = world.chat(visitor)
        first = world.report(first_chat)
        # Both links otherwise land in SQLite's same second
        world.db.query(TicketSession).update({TicketSession.linked_at: datetime.now(timezone.utc) - timedelta(days=1)})
        world.db.commit()
        latest = world.chat(visitor)
        world.report(latest, same_issue_as=first["ticket_id"])
        [ticket] = world.tickets()
        assert TicketService(world.db)._primary_session(ticket).session_id == latest.session_id

    @pytest.mark.asyncio
    async def test_the_investigator_reads_the_chat_that_opened_it_and_the_last_one(self, world):
        visitor = world.customer()
        chats = [world.chat(visitor) for _ in range(3)]
        number = world.report(chats[0])["ticket_id"]
        for chat in chats[1:]:
            world.report(chat, same_issue_as=number)
        for minute, (chat, said) in enumerate(zip(chats, ["Error E-17 at login", "Any news?", "It is still broken"])):
            world.says(chat, said)
            # They all otherwise land in SQLite's same second
            world.db.query(TicketSession).filter_by(session_id=chat.session_id).update(
                {TicketSession.linked_at: datetime.now(timezone.utc) + timedelta(minutes=minute)})

        transcript = await _linked_transcript(TicketService(world.db), world.tickets()[0])

        assert transcript == ("Customer: Error E-17 at login\n\n"
                              "Later, in a new conversation:\nCustomer: It is still broken")


class TestDifferentIssue:
    def test_it_gets_its_own_ticket(self, world):
        visitor = world.customer()
        world.report(world.chat(visitor))

        result = world.report(world.chat(visitor), "Wrong invoice", "VAT is off.", same_issue_as=NEW_ISSUE)

        assert result["success"] and not result["updated"]
        assert [t.title for t in world.tickets()] == ["Login fails", "Wrong invoice"]

    def test_the_ais_answer_survives_agno(self, world):
        # agno rewrites some words a model passes a tool ("none" to None)
        from agno.utils.functions import get_function_call
        tools = world.tools(world.chat(world.customer()))
        call = get_function_call("create_ticket", json.dumps({"same_issue_as": NEW_ISSUE}), functions=tools.functions)
        assert call.arguments == {"same_issue_as": NEW_ISSUE}

    def test_the_ai_can_pick_between_several(self, world):
        visitor = world.customer()
        world.report(world.chat(visitor))
        invoice = world.report(world.chat(visitor), "Wrong invoice", "VAT is off.", same_issue_as=NEW_ISSUE)
        chat = world.chat(visitor)

        assert [t["title"] for t in world.open_tickets(chat)] == ["Wrong invoice", "Login fails"]
        result = world.report(chat, same_issue_as=invoice["ticket_id"])
        assert result["ticket_id"] == invoice["ticket_id"] and len(world.tickets()) == 2

    def test_a_model_that_never_answers_does_not_lose_the_report(self, world):
        visitor = world.customer()
        world.report(world.chat(visitor))
        tools = world.tools(world.chat(visitor))
        first = json.loads(tools.create_ticket(summary="Wrong invoice", description="VAT is off."))
        second = json.loads(tools.create_ticket(summary="Wrong invoice", description="VAT is off."))
        assert (first["success"], second["success"]) == (False, True)
        assert len(world.tickets()) == 2

    def test_a_visitor_without_tickets_is_asked_nothing(self, world):
        chat = world.chat(world.customer())
        assert world.open_tickets(chat) == []
        assert world.report(chat)["success"] is True


class TestTicketStatus:
    @pytest.mark.parametrize("status", [
        TicketStatus.OPEN, TicketStatus.TRIAGING, TicketStatus.INVESTIGATING, TicketStatus.AWAITING_APPROVAL,
        TicketStatus.IN_PROGRESS, TicketStatus.REOPENED,
    ])
    def test_an_unresolved_ticket_is_updated_and_keeps_its_status(self, world, status):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        world.set_status(first["ticket_id"], status)
        world.report(world.chat(visitor), same_issue_as=first["ticket_id"])
        [ticket] = world.tickets()
        assert ticket.status == status.value

    @pytest.mark.parametrize("status", [TicketStatus.RESOLVED, TicketStatus.CLOSED])
    def test_a_finished_ticket_stays_finished_and_a_new_one_opens(self, world, status):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        world.set_status(first["ticket_id"], status)
        chat = world.chat(visitor)

        assert world.open_tickets(chat) == []
        result = world.report(chat, same_issue_as=first["ticket_id"])

        assert result["updated"] is False
        assert [t.status for t in world.tickets()] == [status.value, TicketStatus.OPEN.value]

    def test_one_waiting_for_confirmation_is_reopened(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        ticket = world.set_status(first["ticket_id"], TicketStatus.RESOLVED_PENDING_CONFIRMATION)
        ticket.confirmation_requested_at = datetime.now(timezone.utc)
        world.db.commit()
        chat = world.chat(visitor)

        result = world.report(chat, same_issue_as=first["ticket_id"])

        [ticket] = world.tickets()
        world.db.refresh(chat)
        assert result["status"] == ticket.status == chat.ticket_status == TicketStatus.REOPENED.value
        # Or the confirmation timeout would close it with the report unread
        assert ticket.confirmation_requested_at is None and ticket.reopened_count == 1


class TestSomeoneElsesTickets:
    """Ways a chat might be told of, or add to, a ticket that isn't its visitor's."""

    def _untouched(self, world, number):
        ticket = next(t for t in world.tickets() if t.display_number == number)
        return [a for a in ticket.activities if a.activity_type == TicketActivityType.CUSTOMER_REPLIED.value] == []

    def _cannot_reach(self, world, chat, number):
        assert not world.open_tickets(chat)
        self._not_told(world, chat, number)
        result = world.report(chat, same_issue_as=number)
        assert result["success"] and result["ticket_id"] != number
        assert self._untouched(world, number)

    def _not_told(self, world, chat, number):
        # The same answer as for a number no ticket has: not even that it exists
        assert world.status(chat, number) == world.status(chat, "TKT-99999")

    def test_an_email_typed_in_chat(self, world):
        owner = world.customer(email="owner@acme.com")
        theirs = world.report(world.chat(owner))
        chat = world.chat(world.customer(key="browser-b"), key="browser-b")

        result = world.report(chat, customer_email="owner@acme.com", customer_name="Owner",
                              same_issue_as=theirs["ticket_id"])

        assert result["ticket_id"] != theirs["ticket_id"] and self._untouched(world, theirs["ticket_id"])

    def test_an_email_typed_in_the_widget_form(self, world):
        # The form binds the visitor to the customer who has that address
        owner = world.customer(email="owner@acme.com")
        theirs = world.report(world.chat(owner))
        self._cannot_reach(world, world.chat(owner, key="browser-b"), theirs["ticket_id"])

    def test_an_email_typed_in_the_form_of_a_ticket_the_team_linked_to_its_owner(self, world):
        owner = world.customer(email="owner@acme.com")
        world.chat(owner)
        first = world.report(world.chat(owner, key="browser-b"))
        [ticket] = world.tickets()
        ticket.customer_id = owner.id
        world.db.commit()
        self._cannot_reach(world, world.chat(owner, key="browser-b"), first["ticket_id"])

    def test_an_impostors_ticket_once_the_owner_signs_in(self, world):
        # The impostor typed the address first; then the site vouched for its owner
        customer = world.customer(key="browser-b", email="owner@acme.com")
        planted = world.report(world.chat(customer, key="browser-b"))
        customer.is_authenticated = True
        world.db.commit()
        self._cannot_reach(world, world.chat(customer, key=None), planted["ticket_id"])

    def test_another_visitor(self, world):
        theirs = world.report(world.chat(world.customer()))
        self._cannot_reach(world, world.chat(world.customer(key="browser-b"), key="browser-b"), theirs["ticket_id"])

    def test_another_organization(self, world):
        other = Organization(id=uuid4(), name="Other", domain="other.example", timezone="UTC")
        world.db.add(other)
        world.db.commit()
        # Even with the same address, and the same browser key
        owner = world.customer(email="owner@acme.com", org_id=other.id)
        theirs = world.report(world.chat(owner))
        chat = world.chat(world.customer(email="owner@acme.com"))

        assert world.open_tickets(chat) == []
        self._not_told(world, chat, theirs["ticket_id"])
        world.report(chat, same_issue_as=theirs["ticket_id"])
        [foreign] = [t for t in world.tickets() if t.organization_id == other.id]
        assert world.db.query(TicketActivity).filter(
            TicketActivity.ticket_id == foreign.id,
            TicketActivity.activity_type == TicketActivityType.CUSTOMER_REPLIED.value).count() == 0

    def test_a_ticket_the_team_gave_to_someone_else(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))
        [ticket] = world.tickets()
        ticket.customer_id = world.customer(key=None, email="owner@acme.com").id
        world.db.commit()
        self._cannot_reach(world, world.chat(visitor), first["ticket_id"])

    def test_the_title_the_team_rewrote_is_not_shown(self, world):
        visitor = world.customer()
        world.report(world.chat(visitor))
        [ticket] = world.tickets()
        ticket.original_title, ticket.title = ticket.title, "VIP churn risk: auth outage"
        world.db.commit()
        assert world.open_tickets(world.chat(visitor))[0]["title"] == "Login fails"


class TestAskingByNumber:
    """The customer asks after a ticket by its number."""

    def test_the_tickets_own_chat(self, world):
        chat = world.chat(world.customer())
        number = world.report(chat)["ticket_id"]
        assert world.status(chat, number) == {"exists": True, "ticket_id": number, "status": TicketStatus.OPEN.value,
                                              "priority": "medium", "title": "Login fails"}

    def test_each_ticket_of_a_chat_the_team_opened_another_from(self, world):
        chat = world.chat(world.customer())
        first = world.report(chat)["ticket_id"]
        second, _ = TicketService(world.db).create_ticket(world.org_id, "Wrong VAT", session_id=chat.session_id)
        world.db.commit()
        assert world.status(chat, first)["title"] == "Login fails"
        assert world.status(chat, second.display_number)["title"] == "Wrong VAT"

    def test_the_tickets_own_chat_even_when_its_visitor_only_typed_who_they_are(self, world):
        chat = world.chat(world.customer(email="owner@acme.com"), key="browser-b")
        number = world.report(chat)["ticket_id"]
        assert world.status(chat, number)["exists"] is True

    @pytest.mark.parametrize("status", [TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED, TicketStatus.CLOSED])
    @pytest.mark.parametrize("written", ["TKT-1", "tkt-1", "1"])
    def test_one_of_theirs_from_an_earlier_chat(self, world, status, written):
        visitor = world.customer()
        number = world.report(world.chat(visitor))["ticket_id"]
        world.set_status(number, status)
        found = world.status(world.chat(visitor), written)
        assert (found["ticket_id"], found["status"]) == (number, status.value)

    def test_a_chat_with_a_ticket_of_its_own_can_still_ask_after_another(self, world):
        visitor = world.customer()
        first = world.report(world.chat(visitor))["ticket_id"]
        chat = world.chat(visitor)
        world.report(chat, summary="Wrong VAT", same_issue_as=NEW_ISSUE)
        assert world.status(chat, first)["title"] == "Login fails"

    def test_no_card_for_a_ticket_from_another_chat(self, world):
        visitor = world.customer()
        number = world.report(world.chat(visitor))["ticket_id"]
        tools = world.tools(world.chat(visitor))
        tools.get_ticket_status(number)
        assert tools.turn_events.of(TICKET_EVENT) == []

    @pytest.mark.parametrize("number", ["", None, "nonsense", "TKT-", "TKT-99999"])
    def test_a_number_no_ticket_has(self, world, number):
        assert world.status(world.chat(world.customer()), number)["exists"] is False

    def test_the_title_the_team_rewrote_is_not_shown(self, world):
        chat = world.chat(world.customer())
        number = world.report(chat)["ticket_id"]
        [ticket] = world.tickets()
        ticket.original_title, ticket.title = ticket.title, "VIP churn risk: auth outage"
        world.db.commit()
        assert world.status(chat, number)["title"] == "Login fails"


class TestSignedInVisitor:
    def test_their_ticket_is_found_from_any_device(self, world):
        # Chats a site-issued token started carry no browser key
        user = world.customer(key=None, email="owner@acme.com", is_authenticated=True)
        first = world.report(world.chat(user, key=None))
        world.report(world.chat(user, key=None), same_issue_as=first["ticket_id"])
        assert len(world.tickets()) == 1


class TestChannels:
    def _channel_chat(self, world, customer, channel, conversation_id) -> SessionToAgent:
        account = world.db.query(ChannelAccount).filter(ChannelAccount.channel_type == channel).first()
        if account is None:
            account = ChannelAccount(organization_id=world.org_id, channel_type=channel, external_account_id="acct",
                                     encrypted_credentials="x", webhook_secret="x")
            world.db.add(account)
            world.db.commit()
        chat = world.chat(customer, key=None, channel=channel)
        world.db.add(ChannelConversation(channel_account_id=account.id, channel_type=channel, session_id=chat.session_id,
                                         organization_id=world.org_id, agent_id=world.agent_id, customer_id=customer.id,
                                         external_conversation_id=conversation_id, external_user_id="u1"))
        world.db.commit()
        return chat

    @pytest.mark.parametrize("channel,conversation_id", [
        ("whatsapp", "447700900000"), ("telegram", "4242"), ("slack", "D111:1.1"), ("messenger", "psid"),
        ("instagram", "igsid"), ("line", "U1"),
    ])
    def test_a_private_chat_finds_the_customers_ticket(self, world, channel, conversation_id):
        person = world.customer(key=None)
        world.report(self._channel_chat(world, person, channel, conversation_id))
        assert len(world.open_tickets(self._channel_chat(world, person, channel, conversation_id))) == 1

    @pytest.mark.parametrize("channel,conversation_id", [
        ("telegram", "-100200"), ("slack", "C111:2.2"), ("email", "owner@acme.com#t2"),
    ])
    def test_a_shared_or_unproven_chat_does_not(self, world, channel, conversation_id):
        person = world.customer(key=None)
        first = world.report(self._channel_chat(world, person, channel, conversation_id))
        chat = self._channel_chat(world, person, channel, conversation_id)
        assert world.open_tickets(chat) == []
        assert world.status(chat, first["ticket_id"])["exists"] is False
        assert world.report(chat, same_issue_as=first["ticket_id"])["updated"] is False

    def test_a_group_chats_ticket_stays_out_of_a_private_one(self, world):
        # Anyone in the group could have written on it
        person = world.customer(key=None)
        number = world.report(self._channel_chat(world, person, "telegram", "-100200"))["ticket_id"]
        chat = self._channel_chat(world, person, "telegram", "4242")
        assert world.open_tickets(chat) == []
        assert world.status(chat, number)["exists"] is False

    def test_a_private_chats_ticket_stays_out_of_a_group(self, world):
        person = world.customer(key=None)
        world.report(self._channel_chat(world, person, "telegram", "4242"))
        assert world.open_tickets(self._channel_chat(world, person, "telegram", "-100200")) == []

    def test_one_channel_does_not_reach_into_another(self, world):
        person = world.customer(key=None)
        world.report(self._channel_chat(world, person, "whatsapp", "447700900000"))
        assert world.open_tickets(world.chat(person, key=None)) == []


class TestSeveralInOneChat:
    """A visitor can send a form in a chat that already has a ticket."""

    @pytest.fixture
    def chat(self, world):
        return world.chat(world.customer())

    def _form(self, world, chat, title):
        ticket, _ = TicketService(world.db).create_ticket(
            organization_id=world.org_id, title=title, description=title, source=TicketSource.FORM,
            session_id=chat.session_id)
        world.db.commit()
        return ticket

    def _check(self, world, chat):
        return json.loads(world.tools(chat).check_existing_ticket())

    def test_after_a_form_the_ai_says_which_issue_it_is(self, world, chat):
        sent = self._form(world, chat, "Won't print")
        assert [t["ticket_id"] for t in self._check(world, chat)["open_tickets"]] == [sent.display_number]
        assert world.report(chat)["success"] is False
        assert world.report(chat, same_issue_as=sent.display_number)["ticket_id"] == sent.display_number
        assert world.report(chat, same_issue_as=NEW_ISSUE)["ticket_id"] != sent.display_number
        assert len(world.tickets()) == 2

    def test_all_are_listed_and_asked_after(self, world, chat):
        first, second = self._form(world, chat, "Won't print"), self._form(world, chat, "Wrong bill")
        world.set_status(first.display_number, TicketStatus.RESOLVED)
        both = {first.display_number, second.display_number}
        found = self._check(world, chat)
        assert {t["ticket_id"] for t in found["tickets"]} == both
        assert [t["ticket_id"] for t in found["open_tickets"]] == [second.display_number]
        status = json.loads(world.tools(chat).get_ticket_status())
        assert {t["ticket_id"] for t in status["tickets"]} == both

    def test_the_chat_shows_the_newest_open_one(self, world, chat):
        first, second = self._form(world, chat, "Won't print"), self._form(world, chat, "Wrong bill")
        assert chat.ticket_id == second.display_number
        service = TicketService(world.db)
        service.transition_status(second, TicketStatus.IN_PROGRESS)
        assert (chat.ticket_id, chat.ticket_status) == (second.display_number, "in_progress")
        service.transition_status(second, TicketStatus.RESOLVED)
        assert (chat.ticket_id, chat.ticket_status) == (first.display_number, "open")
        service.transition_status(first, TicketStatus.CLOSED)
        assert chat.ticket_id == second.display_number


def test_a_form_can_be_kept_from_starting_an_ai_run(world):
    settings = TicketSettingsRepository(world.db).get_or_create(world.org_id)
    settings.auto_investigate_on_create = True
    ticket, _ = TicketService(world.db).create_ticket(organization_id=world.org_id, title="x", auto_triage=False)
    assert world.db.query(InvestigationRun).filter_by(ticket_id=ticket.id).count() == 0
