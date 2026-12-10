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

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — registers the routers
from app.core.application import app
from app.core.auth import get_current_organization, get_current_user
from app.database import get_db
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import number_status_fields, send_problem_record
from app.services import whatsapp_number_status
from app.services.whatsapp_number_status import refresh_number_status

BASE = "/api/v1/channels"
TEST_NUMBER = {"id": "PN1", "display_phone_number": "+1 555-179-0204", "verified_name": "Test Number",
               "code_verification_status": "NOT_VERIFIED", "quality_rating": "UNKNOWN", "account_mode": "SANDBOX",
               "health_status": {"can_send_message": "AVAILABLE", "entities": []}}


@pytest.fixture
def account(db, test_organization):
    return ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="whatsapp", external_account_id="PN1",
        credentials={"access_token": "token"}, display_name="Test Number")


@pytest.fixture
def graph(monkeypatch):
    mock = AsyncMock(return_value=(True, TEST_NUMBER))
    monkeypatch.setattr(whatsapp_number_status, "graph_get", mock)
    return mock


@pytest.fixture
def client(db, test_user, test_organization):
    async def override_user():
        return test_user

    async def override_org():
        return test_organization

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_current_organization] = override_org
    app.dependency_overrides[get_db] = override_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_refresh_keeps_the_fields_and_reuses_a_recent_read(db, account, graph):
    assert await refresh_number_status(db, account) is True
    stored = number_status_fields(account)
    assert stored["account_mode"] == "SANDBOX" and "id" not in stored and stored["checked_at"]
    # Opened again a moment later: no second call to Meta
    assert await refresh_number_status(db, account) is False
    assert graph.await_count == 1
    assert await refresh_number_status(db, account, force=True) is True


@pytest.mark.asyncio
async def test_an_older_graph_version_falls_back_to_basic_fields(db, account, monkeypatch):
    graph = AsyncMock(side_effect=[(False, {"error": {"code": 100, "message": "(#100) nonexisting field"}}),
                                   (True, {"display_phone_number": "+27 76", "quality_rating": "GREEN"})])
    monkeypatch.setattr(whatsapp_number_status, "graph_get", graph)
    assert await refresh_number_status(db, account) is True
    assert "account_mode" not in graph.await_args.kwargs["params"]["fields"]
    assert number_status_fields(account)["quality_rating"] == "GREEN"


@pytest.mark.asyncio
async def test_a_blocked_number_gets_its_send_problem(db, account, monkeypatch):
    blocked = {"display_phone_number": "+27 76", "health_status": {"can_send_message": "BLOCKED", "entities": [
        {"entity_type": "WABA", "can_send_message": "BLOCKED",
         "errors": [{"error_code": 141006, "error_description": "Payment method error."}]}]}}
    monkeypatch.setattr(whatsapp_number_status, "graph_get", AsyncMock(return_value=(True, blocked)))
    await refresh_number_status(db, account)
    assert send_problem_record(account).code == "141006"


@pytest.mark.asyncio
async def test_a_payment_block_meta_lifted_is_cleared_but_a_lock_is_kept(db, account, graph, monkeypatch):
    from app.channels.whatsapp_send_problems import SendProblem
    from app.services.channel_send_problems import record_send_problem
    monkeypatch.setattr("app.services.channel_send_problems.email_send_problem", None)
    record_send_problem(db, account, SendProblem(error="Payment method error.", code="141006"))
    await refresh_number_status(db, account, force=True)  # health: AVAILABLE
    assert send_problem_record(account) is None

    record_send_problem(db, account, SendProblem(error="Business account has been locked.", code="131031",
                                                 health_ok=True))
    await refresh_number_status(db, account, force=True)
    assert send_problem_record(account).code == "131031"


@pytest.mark.asyncio
async def test_unreadable_keeps_what_was_known(db, account, monkeypatch):
    monkeypatch.setattr(whatsapp_number_status, "graph_get",
                        AsyncMock(return_value=(False, {"error": {"code": 190}})))
    assert await refresh_number_status(db, account) is False
    assert number_status_fields(account) is None


def test_the_endpoint_returns_the_status_line(client, account, graph):
    response = client.post(f"{BASE}/accounts/{account.id}/number-status")
    assert response.status_code == 200, response.text
    status = response.json()["number_status"]
    assert status["state"] == "test" and status["test_number"] is True
    assert status["headline"] == "Test number: can only message up to 5 numbers you add in Meta"
    # And the account list carries it too
    listed = client.get(f"{BASE}/accounts").json()
    assert next(a for a in listed if a["id"] == str(account.id))["number_status"]["state"] == "test"


def test_the_endpoint_is_whatsapp_only(client, db, test_organization, graph):
    page = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="telegram", external_account_id="77",
        credentials={"bot_token": "77:t"})
    assert client.post(f"{BASE}/accounts/{page.id}/number-status").status_code == 400
    graph.assert_not_awaited()
