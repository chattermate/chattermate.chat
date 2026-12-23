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

"""A run called off while the AI works on it changes nothing any more."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.investigation import InvestigationRun, InvestigationRunType
from app.models.ticket import Ticket, TicketStatus
from app.repositories.ticket import TicketRepository
from app.services.ticket import TicketService
from app.workers import ticket_investigator
from app.workers.ticket_investigator import process_run

TRIAGE = SimpleNamespace(title="Print module fails", priority="high", severity=None, intent="bug",
                         summary="It stops", confidence=0.9, tags=[])
RCA = SimpleNamespace(summary="Found", remediation="Update", conclusion=None, customer_summary="Update it",
                      confidence=1.0, version=1)


@pytest.fixture(autouse=True)
def around_the_agent(db, monkeypatch):
    monkeypatch.setattr("app.services.ticket.embed_ticket_text", lambda *a: None)
    monkeypatch.setattr(ticket_investigator, "embed_ticket_text", lambda *a: None)
    monkeypatch.setattr(ticket_investigator, "SessionLocal", _sessions(db))
    monkeypatch.setattr(ticket_investigator, "emit_ticket_update", AsyncMock())
    monkeypatch.setattr(ticket_investigator, "decrypt_api_key", lambda key: "key")
    config = SimpleNamespace(model_type="OPENAI", model_name="m", encrypted_api_key="x", settings=None)
    monkeypatch.setattr(ticket_investigator.AIConfigRepository, "get_active_config", lambda *a: config)


def _sessions(db):
    return sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())


def _close_elsewhere(db, ticket_id, cancel=True):
    """What a merge does, in a request of its own."""
    with _sessions(db)() as other:
        ticket, service = TicketRepository(other).get_by_id(ticket_id), TicketService(other)
        if cancel:
            service.cancel_run(ticket)
        service.transition_status(ticket, TicketStatus.CLOSED)
        other.commit()


def _new_run(db, org, run_type=InvestigationRunType.TRIAGE):
    ticket, _ = TicketService(db).create_ticket(organization_id=org.id, title="Printer stops")
    db.commit()
    run = db.query(InvestigationRun).filter_by(ticket_id=ticket.id).one()
    run.run_type = run_type
    db.commit()
    return ticket.id, run.id


async def _work(run_id, answer):
    agent = SimpleNamespace(triage=answer, input_tokens=5, output_tokens=1, provider_errors=[],
                            build_context_message=lambda *a, **k: "")
    with patch("app.agents.ticket_investigator.TicketInvestigatorAgent", return_value=agent):
        await process_run(run_id)


def _after(db, ticket_id, run_id):
    db.expire_all()
    return db.get(Ticket, ticket_id), db.get(InvestigationRun, run_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [None, RuntimeError("provider down"), asyncio.TimeoutError()])
async def test_a_cancelled_triage_leaves_the_ticket_alone(db, test_organization, error):
    ticket_id, run_id = _new_run(db, test_organization)

    async def answer(*_):
        _close_elsewhere(db, ticket_id)
        if error:
            raise error
        return TRIAGE

    await _work(run_id, answer)
    ticket, run = _after(db, ticket_id, run_id)
    assert (ticket.status, ticket.title, run.status) == ("closed", "Printer stops", "cancelled")
    assert run.input_tokens == 5  # what it used still counts


@pytest.mark.asyncio
async def test_a_ticket_closed_during_triage_stays_closed(db, test_organization):
    ticket_id, run_id = _new_run(db, test_organization)

    async def answer(*_):
        _close_elsewhere(db, ticket_id, cancel=False)
        return TRIAGE

    await _work(run_id, answer)
    ticket, run = _after(db, ticket_id, run_id)
    assert (ticket.status, ticket.title, run.status) == ("closed", "Print module fails", "completed")


@pytest.mark.asyncio
async def test_an_undisturbed_triage_is_applied(db, test_organization):
    ticket_id, run_id = _new_run(db, test_organization)
    await _work(run_id, AsyncMock(return_value=TRIAGE))
    ticket, run = _after(db, ticket_id, run_id)
    assert (ticket.status, ticket.title, run.status) == ("open", "Print module fails", "completed")


@pytest.mark.asyncio
@pytest.mark.parametrize("during", ["search", "analysis"])
async def test_a_cancelled_investigation_proposes_nothing(db, test_organization, during):
    ticket_id, run_id = _new_run(db, test_organization, InvestigationRunType.INVESTIGATION)

    async def step(name, result):
        if name == during:
            _close_elsewhere(db, ticket_id)
        return result

    autonomy = AsyncMock(return_value="proposed")
    with (patch.object(ticket_investigator, "_investigate_with_tools", lambda *a: step("search", ([], False))),
          patch("app.services.ticket_investigation.synthesize_and_store_rca", lambda *a: step("analysis", RCA)),
          patch.object(ticket_investigator, "_apply_autonomy", autonomy)):
        await _work(run_id, None)
    ticket, run = _after(db, ticket_id, run_id)
    assert (ticket.status, run.status) == ("closed", "cancelled")
    autonomy.assert_not_awaited()
