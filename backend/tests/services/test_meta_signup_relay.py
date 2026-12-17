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

A Meta login kept on the server until it is connected (services/meta_signup_relay).
"""

import uuid

import pytest

import app.core.oauth_state as oauth_state
from app.services import meta_signup_relay as relay


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(oauth_state, "get_redis", lambda: None)
    oauth_state._fallback.clear()
    yield
    oauth_state._fallback.clear()


@pytest.fixture
def state():
    return str(uuid.uuid4())


def register(state, owner="org:1", **kwargs):
    return relay.register(state, owner, finisher="whatsapp", organization_id="1", **kwargs)


def test_a_login_is_kept_with_how_to_finish_it(state):
    assert register(state, params={"redirect_uri": "https://app/meta-oauth-callback.html"}, back="/settings")
    assert relay.login_for(state) == {
        "owner": "org:1", "finisher": "whatsapp", "organization_id": "1",
        "params": {"redirect_uri": "https://app/meta-oauth-callback.html"}, "back": "/settings"}


def test_its_owner_sees_it_waiting_then_finishing(state):
    register(state)
    assert relay.status(state, "org:1") == {"status": relay.WAITING}
    assert relay.deliver(state, "CODE", None) is None
    assert relay.status(state, "org:1") == {"status": relay.FINISHING}
    relay.save_outcome(state, {"status": relay.CONNECTED, "account": {"id": "a"}})
    # Read as often as asked, so a page opened again sees it too
    assert relay.status(state, "org:1") == {"status": relay.CONNECTED, "account": {"id": "a"}}
    assert relay.status(state, "org:1") == {"status": relay.CONNECTED, "account": {"id": "a"}}


def test_nobody_else_sees_it(state):
    register(state)
    relay.save_outcome(state, {"status": relay.CONNECTED})
    assert relay.status(state, "org:2") is None
    assert relay.status(str(uuid.uuid4()), "org:1") is None


def test_delivery_says_where_the_page_wants_people_back(state):
    register(state, back="https://x.myshopify.com/admin/apps/k")
    assert relay.deliver(state, "CODE", None) == "https://x.myshopify.com/admin/apps/k"


def test_a_state_already_registered_by_another_owner_is_refused(state):
    assert register(state)
    assert not register(state, "org:2")
    # The same owner asking again is fine, and keeps the first registration
    assert register(state)
    assert relay.login_for(state)["owner"] == "org:1"


def test_a_result_delivered_before_the_login_is_registered_is_kept(state):
    assert relay.deliver(state, "CODE", None) is None
    register(state)
    assert relay.result_for(state) == {"code": "CODE", "error": None}


def test_the_first_delivery_wins(state):
    relay.deliver(state, "REAL", None)
    relay.deliver(state, "FORGED", None)
    assert relay.result_for(state) == {"code": "REAL", "error": None}


def test_a_code_is_claimed_once(state):
    assert relay.claim(state)
    assert not relay.claim(state)


def test_meta_s_session_is_kept_for_the_owner_only(state):
    register(state)
    assert not relay.remember_session(state, "org:2", {"waba_id": "9"})
    assert relay.session_for(state) == {}
    assert relay.remember_session(state, "org:1", {"waba_id": "1", "phone_number_id": "2"})
    assert not relay.remember_session(state, "org:1", {"waba_id": "9"})
    assert relay.session_for(state) == {"waba_id": "1", "phone_number_id": "2"}


def test_no_session_before_the_login_is_registered(state):
    assert not relay.remember_session(state, "org:1", {"waba_id": "1"})


def test_it_expires(state, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(oauth_state.time, "time", lambda: now)
    register(state)
    relay.deliver(state, "CODE", None)
    relay.save_outcome(state, {"status": relay.CONNECTED})
    now += relay.RELAY_TTL_SECONDS + 1
    assert relay.status(state, "org:1") is None
    assert relay.result_for(state) is None


def test_a_long_signup_still_comes_back(state, monkeypatch):
    # Past the OAuth states' ten minutes: verifying the number can take a while
    now = 1_000_000.0
    monkeypatch.setattr(oauth_state.time, "time", lambda: now)
    register(state)
    now += 20 * 60
    relay.deliver(state, "CODE", None)
    now += 5 * 60
    assert relay.status(state, "org:1") == {"status": relay.FINISHING}


def test_a_storage_failure_reads_as_nothing(state, monkeypatch):
    def broken(*args, **kwargs):
        raise ConnectionError("redis down")
    monkeypatch.setattr(relay, "store_state", broken)
    monkeypatch.setattr(relay, "peek_state", broken)
    assert register(state) is False
    assert relay.deliver(state, "CODE", None) is None
    assert relay.claim(state) is False
    assert relay.remember_session(state, "org:1", {}) is False
    assert relay.status(state, "org:1") is None
    relay.save_outcome(state, {"status": relay.CONNECTED})


def test_a_person_finds_their_last_login_until_they_ve_seen_its_end(state):
    register(state, person="org:1:user:1")
    assert relay.latest("org:1:user:1", "org:1") == state
    assert relay.latest("org:1:user:2", "org:1") is None
    assert relay.latest("org:1:user:1", "org:2") is None
    relay.forget("org:1:user:1", state)
    assert relay.latest("org:1:user:1", "org:1") is None


def test_forgetting_an_older_login_keeps_the_newer_one(state):
    register(state, person="org:1:user:1")
    newer = str(uuid.uuid4())
    register(newer, person="org:1:user:1")
    relay.forget("org:1:user:1", state)
    assert relay.latest("org:1:user:1", "org:1") == newer


def test_someone_else_s_state_never_becomes_their_latest(state):
    register(state, "org:2")
    assert not register(state, person="org:1:user:1")
    assert relay.latest("org:1:user:1", "org:1") is None
