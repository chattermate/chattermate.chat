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

"""What an installed extension can add to tickets, and that nothing changes
without one."""

import re
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

import app as app_package
from app.api.tickets import _get_ticket_to_change
from app.models.investigation import InvestigationRun
from app.models.ticket import Ticket, TicketStatus
from app.models.ticket_activity import TicketActivity, TicketActivityType
from app.services import ticket_extensions
from app.services.customer_erasure import erase_customers
from app.services.ticket import TicketService
from app.services.ticket_extensions import TicketExtension
from app.services.ticket_files import TicketFile
from app.workers.ticket_investigator import _apply_triage, _fail_run

STATUS_WRITE = re.compile(r"\bticket\w*\.status\s*=(?!=)|\bTicket\.status\s*:")


@pytest.fixture(autouse=True)
def no_embeddings():
    with patch("app.services.ticket.embed_ticket_text", return_value=None):
        yield


class Recorder(TicketExtension):
    """Remembers each hook's calls; the attributes set its answers."""

    def __init__(self):
        self.changes = []
        self.replies = []
        self.reopened = 0
        self.locked_title = False
        self.locked_priority = False
        self.reason = None
        self.may_notify = True
        self.also = []
        self.files = []

    def ticket_changed(self, db, ticket, origin):
        self.changes.append((str(ticket.status), ticket.title, origin))

    def keeps_title(self, db, ticket):
        return self.locked_title

    def keeps_priority(self, db, ticket):
        return self.locked_priority

    def matches_search(self, organization_id, term):
        return Ticket.intent == term

    def read_only_reason(self, db, ticket):
        return self.reason

    def notifies_customer(self, db, ticket):
        return self.may_notify

    def before_resolve(self, db, ticket, actor_type):
        ticket.customer_resolution_message = "From the extension"

    def resolved_with(self, db, ticket):
        return self.also

    def resolution_files(self, db, ticket):
        return self.files

    def before_reopen(self, db, ticket):
        self.reopened += 1

    def customer_replied(self, db, ticket, activity):
        self.replies.append(activity.body)

    def erase(self, db, ticket_ids):
        return self.files


@pytest.fixture
def extension():
    recorder = Recorder()
    ticket_extensions.register(recorder)
    return recorder


@pytest.fixture
def service(db):
    return TicketService(db)


def make_ticket(service, org, **overrides) -> Ticket:
    ticket, _ = service.create_ticket(**{
        "organization_id": org.id, "title": "Printer stops", "description": "On page 1", **overrides})
    service.db.commit()
    return ticket


def test_only_write_status_assigns_a_tickets_status():
    """Anything else would change a ticket without the extension hearing of it."""
    root = Path(app_package.__file__).parent
    writes = [
        f"{path.relative_to(root)}: {line.strip()}"
        for path in root.rglob("*.py") if "tests" not in path.parts
        for line in path.read_text().splitlines() if STATUS_WRITE.search(line)
    ]
    assert writes == ["services/ticket.py: ticket.status = new_status"]


class TestChanges:
    def test_every_status_path_is_announced(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        service.transition_status(ticket, TicketStatus.IN_PROGRESS)
        service.transition_status(ticket, TicketStatus.CLOSED)
        service.reopen(ticket)
        assert [c[0] for c in extension.changes] == ["in_progress", "closed", "reopened"]
        assert extension.reopened == 1

    def test_the_origin_is_passed_on(self, db, extension, test_organization):
        ticket = make_ticket(TicketService(db), test_organization)
        TicketService(db, origin=test_organization.id).transition_status(ticket, TicketStatus.CLOSED)
        assert extension.changes[-1][2] == test_organization.id

    def test_a_failing_extension_does_not_undo_the_change(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        with patch.object(extension, "ticket_changed", side_effect=RuntimeError("down")):
            service.transition_status(ticket, TicketStatus.IN_PROGRESS)
        db.commit()
        db.expire_all()
        assert ticket.status == "in_progress"

    def test_a_failed_run_puts_the_ticket_back(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        run = service.run_repo.get_active_for_ticket(ticket.id)
        service.write_status(ticket, TicketStatus.INVESTIGATING)
        db.commit()
        _fail_run(db, run, service, ticket, "in_progress", "boom")
        assert ticket.status == "in_progress"
        assert [c[0] for c in extension.changes] == ["investigating", "in_progress"]


class TestTriage:
    @staticmethod
    def _triage(service, ticket):
        result = type("Triage", (), dict(
            title="Print module fails", priority="high", severity=None, intent="bug",
            summary="s", confidence=0.9, tags=["print"]))()
        _apply_triage(service, ticket, result)
        service.db.commit()
        return (service.db.query(TicketActivity)
                .filter(TicketActivity.activity_type == TicketActivityType.AI_TRIAGE).one())

    def test_a_kept_title_becomes_a_suggestion(self, db, service, extension, test_organization):
        extension.locked_title = True
        ticket = make_ticket(service, test_organization)
        activity = self._triage(service, ticket)
        assert ticket.title == "Printer stops"
        assert ticket.original_title is None
        assert activity.activity_metadata["changes"]["suggested_title"] == "Print module fails"
        assert ticket.priority == "high"

    def test_without_an_extension_the_title_is_rewritten(self, db, service, test_organization):
        ticket = make_ticket(service, test_organization)
        activity = self._triage(service, ticket)
        assert (ticket.title, ticket.original_title) == ("Print module fails", "Printer stops")
        assert "suggested_title" not in activity.activity_metadata["changes"]

    def test_a_kept_priority_becomes_a_suggestion(self, db, service, extension, test_organization):
        extension.locked_priority = True
        ticket = make_ticket(service, test_organization, priority="low")
        changes = self._triage(service, ticket).activity_metadata["changes"]
        assert ticket.priority == "low"
        assert changes["suggested_priority"] == "high" and "priority" not in changes
        assert ticket.title == "Print module fails"

    def test_without_an_extension_the_priority_is_set(self, db, service, test_organization):
        ticket = make_ticket(service, test_organization, priority="low")
        changes = self._triage(service, ticket).activity_metadata["changes"]
        assert ticket.priority == "high"
        assert changes["priority"] == {"from": "low", "to": "high"} and "suggested_priority" not in changes


class TestCustomerMessages:
    @pytest.mark.asyncio
    async def test_resolving_sends_what_the_extension_set_to_everyone(
        self, db, service, extension, test_organization, test_customer
    ):
        ticket = make_ticket(service, test_organization, customer_id=test_customer.id)
        other = make_ticket(service, test_organization, title="Same thing", customer_id=test_customer.id)
        extension.also = [other]
        with patch.object(service, "send_customer_message", AsyncMock()) as send:
            await service.resolve(ticket, outcome="fixed", customer_message="Typed")
        sent = {call.args[0].id: call.args[1] for call in send.await_args_list}
        assert set(sent) == {ticket.id, other.id}
        assert all("From the extension" in text for text in sent.values())
        assert other.display_number in sent[other.id] and ticket.display_number not in sent[other.id]

    @pytest.mark.asyncio
    async def test_the_extensions_files_are_read_once_and_sent_to_each(
        self, db, service, extension, test_organization, test_customer
    ):
        tickets = [make_ticket(service, test_organization, title=str(i), customer_id=test_customer.id)
                   for i in range(2)]
        extension.files = [TicketFile("a.png", "a.png", "image/png")]
        with patch("app.services.ticket_files.load_upload", AsyncMock(return_value=b"x")) as load, \
                patch.object(service, "send_customer_message", AsyncMock()) as send:
            await service.send_answer(tickets[0], "[ticket]", tickets)
        load.assert_awaited_once()
        assert [len(call.kwargs["files"]) for call in send.await_args_list] == [1, 1]

    @pytest.mark.asyncio
    async def test_a_silenced_ticket_reaches_nobody(
        self, db, service, extension, test_organization, test_customer
    ):
        test_customer.email = "sam@example.com"
        extension.may_notify = False
        ticket = make_ticket(service, test_organization, customer_id=test_customer.id)
        assert service.can_notify_customer(ticket) is False
        with patch("app.services.ticket_email.send_ticket_email", AsyncMock(return_value=True)) as send:
            await service.send_customer_message(ticket, "Hello")
        send.assert_not_awaited()

    def test_a_customers_reply_is_announced(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        service.record_customer_email_reply(ticket, "Still broken", "sam@example.com")
        assert extension.replies == ["Still broken"]

    @pytest.mark.parametrize("before, after", [
        (TicketStatus.RESOLVED_PENDING_CONFIRMATION, "reopened"),
        (TicketStatus.CLOSED, "closed"),
        (TicketStatus.IN_PROGRESS, "in_progress"),
    ])
    def test_a_customers_comment_is_theirs_and_reopens_what_waits_for_them(
        self, db, service, extension, test_organization, before, after
    ):
        ticket = make_ticket(service, test_organization)
        service.write_status(ticket, before)
        comment = service.record_customer_comment(ticket, "Still broken")
        assert (comment.activity_type, comment.actor_type, comment.is_internal) == ("comment", "customer", False)
        assert extension.replies == ["Still broken"]
        assert ticket.status == after

    def test_only_a_comment_the_customer_sees_is_announced(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        before = len(extension.changes)
        service.add_comment(ticket, "For us")
        assert len(extension.changes) == before
        service.add_comment(ticket, "For them", is_internal=False)
        assert len(extension.changes) == before + 1


class TestCancellingARun:
    def test_a_working_run_is_called_off_and_the_ticket_put_back(self, db, service, test_organization):
        ticket = make_ticket(service, test_organization)
        run = db.query(InvestigationRun).filter_by(ticket_id=ticket.id).one()
        run.status, run.previous_status = "running", TicketStatus.IN_PROGRESS.value
        service.write_status(ticket, TicketStatus.INVESTIGATING)
        service.cancel_run(ticket)
        assert (run.status, ticket.status) == ("cancelled", "in_progress")
        assert run.finished_at is not None
        service.cancel_run(ticket)  # nothing left to call off
        assert ticket.status == "in_progress"

    def test_a_read_only_ticket_gets_no_new_run(self, db, service, extension, test_organization):
        ticket = make_ticket(service, test_organization)
        service.cancel_run(ticket)
        extension.reason = "Merged"
        assert service.enqueue_run(ticket) is None


def test_the_search_box_also_looks_where_the_extension_says(db, service, extension, test_organization):
    ticket = make_ticket(service, test_organization)
    ticket.intent = "HK14"
    db.commit()
    assert [t.id for t in service.repo.list(test_organization.id, search=" HK14 ")[0]] == [ticket.id]
    assert service.repo.list(test_organization.id, search="nothing")[0] == []


def test_a_read_only_ticket_refuses_changes(db, service, extension, test_organization, test_user):
    ticket = make_ticket(service, test_organization)
    assert _get_ticket_to_change(db, ticket.id, test_user) is ticket
    extension.reason = "Merged into TKT-9"
    with pytest.raises(HTTPException) as refused:
        _get_ticket_to_change(db, ticket.id, test_user)
    assert (refused.value.status_code, refused.value.detail) == (409, "Merged into TKT-9")


def test_erasing_a_customer_returns_the_extensions_files(
    db, service, extension, test_organization, test_customer
):
    make_ticket(service, test_organization, customer_id=test_customer.id)
    extension.files = ["https://files.example/a.png"]
    result = erase_customers(db, [test_customer.id])
    db.commit()
    assert "https://files.example/a.png" in result.attachment_urls
    assert db.query(Ticket).count() == 0
