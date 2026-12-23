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

Meta logins kept on the server: the dashboard registers one and asks how it
is going; the callback page delivers its code from Meta's window (no sign-in).
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.auth import get_current_organization, get_current_user
from app.database import get_db
from app.repositories.channels import ChannelAccountRepository

import app.core.oauth_state as oauth_state
import app.main  # noqa: F401 — ensures routers are registered on the FastAPI app
from app.api.channels import meta_signups
from app.core.application import app
from app.core.config import settings
from app.services import meta_signup_relay as relay

URL = f"{settings.API_V1_STR}/channels/meta/signup-results"
SIGNUPS = f"{settings.API_V1_STR}/channels/meta/signups"
CALLBACK = "https://app.example.com/meta-oauth-callback.html"


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(oauth_state, "get_redis", lambda: None)
    oauth_state._fallback.clear()
    monkeypatch.setattr(meta_signups, "allow_request", lambda *args: True)
    yield
    oauth_state._fallback.clear()


@pytest.fixture
def finished(monkeypatch):
    """The states the server went to finish (meta_signup_finish.finish)."""
    seen = []

    async def finish(state):
        seen.append(state)
    monkeypatch.setattr(meta_signups, "finish", finish)
    return seen


@pytest.fixture
def client(finished):
    # No sign-in: Meta's window has none
    return TestClient(app)


@pytest.fixture
def dashboard(db, test_user, test_organization, finished, monkeypatch):
    """Signed in to the dashboard, where one-click connect is offered."""
    monkeypatch.setattr(meta_signups, "check_signup_access", lambda channel, user: None)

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


def post(client, state, body, content_type="text/plain;charset=UTF-8"):
    return client.post(f"{URL}/{state}", content=body, headers={"content-type": content_type})


def test_keeps_the_result_and_finishes_it(client, finished):
    state = str(uuid.uuid4())
    relay.register(state, "org:1", finisher="whatsapp", organization_id="1",
                   back="https://x.myshopify.com/admin/apps/k/shopify/automations")
    response = post(client, state, '{"code": "CODE", "error": null}')
    assert response.status_code == 200
    assert response.json() == {"back": "https://x.myshopify.com/admin/apps/k/shopify/automations"}
    assert relay.result_for(state) == {"code": "CODE", "error": None}
    assert finished == [state]


def test_an_unregistered_login_gets_no_way_back(client):
    response = post(client, str(uuid.uuid4()), '{"code": "CODE"}')
    assert response.status_code == 200
    assert response.json() == {"back": None}


def test_a_replayed_callback_changes_nothing(client, finished):
    # A link scanner fetched the callback's URL after the person's own browser did
    state = str(uuid.uuid4())
    relay.register(state, "org:1", finisher="whatsapp", organization_id="1")
    post(client, state, '{"code": "CODE"}')
    relay.save_outcome(state, {"status": relay.CONNECTED})
    assert post(client, state, '{"code": "OTHER"}').status_code == 200
    assert relay.result_for(state) == {"code": "CODE", "error": None}
    assert relay.outcome_for(state) == {"status": relay.CONNECTED}


def progress(client, state):
    return client.get(f"{URL}/{state}")


def test_the_callback_page_follows_the_login_without_a_sign_in(client):
    state = str(uuid.uuid4())
    relay.register(state, "org:1", finisher="whatsapp", organization_id="1")
    assert progress(client, state).json() == {"status": relay.WAITING, "channel": "whatsapp", "error": None}
    post(client, state, '{"code": "CODE"}')
    assert progress(client, state).json()["status"] == relay.FINISHING
    relay.save_outcome(state, {"status": relay.CONNECTED, "account": {"id": "secret"}})
    # Never the account: the URL holding the state may be seen by others
    assert progress(client, state).json() == {"status": relay.CONNECTED, "channel": "whatsapp", "error": None}


def test_the_callback_page_hears_why_it_failed(client):
    state = str(uuid.uuid4())
    relay.register(state, "org:1", finisher="messenger", organization_id="1")
    relay.save_outcome(state, {"status": relay.FAILED, "error": "That Page is connected elsewhere"})
    assert progress(client, state).json() == {
        "status": relay.FAILED, "channel": "messenger", "error": "That Page is connected elsewhere"}


def test_a_login_no_page_registered_is_left_to_its_page(client):
    state = str(uuid.uuid4())
    post(client, state, '{"code": "CODE"}')
    assert progress(client, state).status_code == 404


def test_progress_reads_are_limited_apart_from_deliveries(client, monkeypatch):
    buckets = []
    monkeypatch.setattr(meta_signups, "allow_request", lambda key, *args: buckets.append(key) or False)
    assert progress(client, str(uuid.uuid4())).status_code == 429
    assert buckets[0].startswith("meta_signup_progress:")


def test_json_content_type_works_too(client):
    assert post(client, str(uuid.uuid4()), '{"error": "Cancelled"}', "application/json").status_code == 200


@pytest.mark.parametrize("state", ["not-a-state", "ABCDEF00-0000-4000-8000-000000000000", "1" * 36])
def test_only_a_state_our_pages_make(client, state):
    assert post(client, state, '{"code": "CODE"}').status_code == 422


@pytest.mark.parametrize("body", ["", "{}", "not json", "[1]", '{"code": null, "error": null}',
                                  '{"code": "' + "x" * (relay.MAX_CODE_LENGTH + 1) + '"}',
                                  '{"error": "' + "x" * (relay.MAX_ERROR_LENGTH + 1) + '"}'])
def test_refuses_anything_but_a_result(client, body):
    assert post(client, str(uuid.uuid4()), body).status_code == 400


def test_rate_limited_per_address(client, monkeypatch):
    seen = []
    monkeypatch.setattr(meta_signups, "allow_request",
                        lambda key, limit, window: seen.append((key, limit, window)) or False)
    assert post(client, str(uuid.uuid4()), '{"code": "CODE"}').status_code == 429
    assert seen[0][0].startswith("meta_signup_result:")
    assert seen[0][1:] == (meta_signups.DELIVERIES_PER_MINUTE, 60)


@pytest.mark.parametrize("throwaway, limited", [(True, False), (False, True)])
def test_this_machine_is_limited_only_on_a_real_deployment(client, monkeypatch, throwaway, limited):
    monkeypatch.setattr(meta_signups, "allow_request", lambda *args: False)
    monkeypatch.setattr(meta_signups, "forwarded_client_ip", lambda request: "127.0.0.1")
    monkeypatch.setattr(meta_signups, "is_throwaway_environment", lambda: throwaway)
    status = post(client, str(uuid.uuid4()), '{"code": "CODE"}').status_code
    assert status == (429 if limited else 200)


# --- The dashboard's side -------------------------------------------------------------------------

def start(dashboard, state, **body):
    return dashboard.post(f"{SIGNUPS}/{state}", json={"channel": "whatsapp", "redirect_uri": CALLBACK, **body})


def test_registers_a_login_for_the_workspace(dashboard, finished, test_organization):
    state = str(uuid.uuid4())
    assert start(dashboard, state, path="/settings/integrations").status_code == 204
    assert relay.login_for(state) == {
        "owner": f"org:{test_organization.id}", "finisher": "whatsapp",
        "organization_id": str(test_organization.id), "params": {"redirect_uri": CALLBACK},
        "back": "/settings/integrations"}
    # Meta's window may have come back first
    assert finished == [state]


def test_a_reconnect_names_the_account_it_brings_back(dashboard, db, test_organization):
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="whatsapp", external_account_id="PN1",
        credentials={"access_token": "t"}, display_name="Acme")
    state = str(uuid.uuid4())
    assert start(dashboard, state, account_id=str(account.id)).status_code == 204
    assert relay.login_for(state)["params"] == {
        "reconnect": "PN1", "reconnect_name": "Acme", "account_id": str(account.id), "redirect_uri": CALLBACK}


def test_a_reconnect_only_of_this_workspace_s_account_on_that_channel(dashboard, db, test_organization):
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="messenger", external_account_id="PG1",
        credentials={"access_token": "t"})
    assert start(dashboard, str(uuid.uuid4()), account_id=str(account.id)).status_code == 404
    assert start(dashboard, str(uuid.uuid4()), account_id=str(uuid.uuid4())).status_code == 404


@pytest.mark.parametrize("body", [
    {"channel": "telegram"},
    {"redirect_uri": "https://evil.example.com/steal"},
    {"redirect_uri": "https://app.example.com/meta-oauth-callback.html?x=1"},
    {"path": "https://evil.example.com"},
    {"variant": "shopify_whatsapp"},
    {"variant": "nonsense"},
])
def test_refuses_what_the_dashboard_doesn_t_start(dashboard, body):
    assert start(dashboard, str(uuid.uuid4()), **body).status_code in (400, 422)


def test_a_state_someone_else_registered_is_refused(dashboard):
    state = str(uuid.uuid4())
    relay.register(state, "org:other", finisher="whatsapp", organization_id="2")
    assert start(dashboard, state).status_code == 409


def test_one_click_access_is_checked(dashboard, monkeypatch):
    def refuse(channel, user):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not for this account")
    monkeypatch.setattr(meta_signups, "check_signup_access", refuse)
    assert start(dashboard, str(uuid.uuid4())).status_code == 403


def test_tells_the_workspace_how_it_is_going(dashboard, finished):
    state = str(uuid.uuid4())
    start(dashboard, state)
    finished.clear()
    assert dashboard.get(f"{SIGNUPS}/{state}").json()["status"] == relay.WAITING
    assert finished == []
    relay.deliver(state, "CODE", None)
    assert dashboard.get(f"{SIGNUPS}/{state}").json()["status"] == relay.FINISHING
    # Run again, in case its finish was lost (only one whose claim lapsed does anything)
    assert finished == [state]
    relay.save_outcome(state, {"status": relay.FAILED, "error": "That number is already connected"})
    found = dashboard.get(f"{SIGNUPS}/{state}").json()
    assert (found["status"], found["error"]) == (relay.FAILED, "That number is already connected")


def test_another_workspace_s_login_is_not_found(dashboard):
    state = str(uuid.uuid4())
    relay.register(state, "org:other", finisher="whatsapp", organization_id="2")
    relay.save_outcome(state, {"status": relay.CONNECTED})
    assert dashboard.get(f"{SIGNUPS}/{state}").status_code == 404


def test_keeps_what_meta_s_window_named(dashboard):
    state = str(uuid.uuid4())
    start(dashboard, state)
    response = dashboard.post(f"{SIGNUPS}/{state}/session", json={"waba_id": "1", "phone_number_id": "2"})
    assert response.status_code == 204
    assert relay.session_for(state) == {"waba_id": "1", "phone_number_id": "2"}


@pytest.mark.parametrize("session", [{"waba_id": "1; drop"}, {"phone_number_id": "x" * 40}])
def test_meta_s_ids_are_only_digits(dashboard, session):
    state = str(uuid.uuid4())
    start(dashboard, state)
    assert dashboard.post(f"{SIGNUPS}/{state}/session", json=session).status_code == 422


def test_a_way_through_signup_from_an_extension_checks_its_own_choices(dashboard, monkeypatch, finished):
    from app.services import meta_signup_finish

    def prepare(db, organization, params):
        return {"kept": int(params["n"])}

    async def finish(db, login):
        return {}
    monkeypatch.setattr(meta_signup_finish, "_finishers", dict(meta_signup_finish._finishers))
    meta_signup_finish.register_finisher("extra", finish, channel="whatsapp", prepare=prepare)
    state = str(uuid.uuid4())
    assert start(dashboard, state, variant="extra", params={"n": "3"}).status_code == 204
    assert relay.login_for(state)["params"] == {"kept": 3, "redirect_uri": CALLBACK}


def test_a_choice_the_extension_doesn_t_offer_is_refused(dashboard, monkeypatch):
    from pydantic import BaseModel
    from app.services import meta_signup_finish

    class Choice(BaseModel):
        n: int

    async def finish(db, login):
        return {}
    monkeypatch.setattr(meta_signup_finish, "_finishers", dict(meta_signup_finish._finishers))
    meta_signup_finish.register_finisher("extra", finish, channel="whatsapp",
                                         prepare=lambda db, org, params: Choice.model_validate(params).model_dump())
    assert start(dashboard, str(uuid.uuid4()), variant="extra", params={"n": "lots"}).status_code == 422


def test_a_page_that_kept_nothing_finds_the_person_s_last_login(dashboard, db, test_organization):
    assert dashboard.get(f"{SIGNUPS}/latest").status_code == 404
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="messenger", external_account_id="PG1",
        credentials={"access_token": "t"})
    state = str(uuid.uuid4())
    dashboard.post(f"{SIGNUPS}/{state}", json={"channel": "messenger", "redirect_uri": CALLBACK,
                                               "account_id": str(account.id)})
    relay.deliver(state, "CODE", None)
    found = dashboard.get(f"{SIGNUPS}/latest").json()
    assert (found["state"], found["channel"], found["account_id"], found["redirect_uri"], found["status"]) == (
        state, "messenger", str(account.id), CALLBACK, relay.FINISHING)
    # Seen to the end: not found again
    assert dashboard.delete(f"{SIGNUPS}/{state}").status_code == 204
    assert dashboard.get(f"{SIGNUPS}/latest").status_code == 404
