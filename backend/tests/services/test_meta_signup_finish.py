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

A Meta login's code redeemed on the server once both halves are in (services/meta_signup_finish).
"""

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

import app.core.oauth_state as oauth_state
from app.services import meta_signup_finish as finishing
from app.services import meta_signup_relay as relay

pytestmark = pytest.mark.asyncio

ORG_ID = str(uuid.uuid4())


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(oauth_state, "get_redis", lambda: None)
    oauth_state._fallback.clear()
    yield
    oauth_state._fallback.clear()


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """The grace a WhatsApp signup is given for the page to name its number, taken at once."""
    waited = []

    async def sleep(seconds):
        waited.append(seconds)
    monkeypatch.setattr(finishing.asyncio, "sleep", sleep)
    return waited


@pytest.fixture
def db(monkeypatch):
    session = MagicMock()
    session.get.return_value = MagicMock(id=ORG_ID)
    closed = []

    async def off_loop():
        return session
    monkeypatch.setattr(finishing, "session_off_loop", off_loop)
    monkeypatch.setattr(finishing, "close_session", closed.append)
    session.closed = closed
    return session


@pytest.fixture
def calls(monkeypatch):
    """A finisher that records what it was handed."""
    seen = []
    monkeypatch.setattr(finishing, "_finishers", {})

    async def finish(db, login):
        seen.append(login)
        return {"status": relay.CONNECTED, "account": {"id": "acc"}}
    finishing.register_finisher("test", finish, channel="whatsapp")
    return seen


@pytest.fixture
def state():
    return str(uuid.uuid4())


def register(state, finisher="test", params=None):
    relay.register(state, "org:1", finisher=finisher, organization_id=ORG_ID,
                   params=params or {"redirect_uri": "https://app/meta-oauth-callback.html"})


async def test_redeems_the_code_once_both_halves_are_in(state, db, calls):
    register(state)
    await finishing.finish(state)
    assert calls == []
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert [(login.code, login.redirect_uri, login.session) for login in calls] == [
        ("CODE", "https://app/meta-oauth-callback.html", {})]
    assert relay.status(state, "org:1") == {"status": relay.CONNECTED, "account": {"id": "acc"}}
    assert db.closed == [db]


async def test_a_code_delivered_first_is_redeemed_when_the_login_registers(state, db, calls):
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    register(state)
    await finishing.finish(state)
    assert len(calls) == 1


async def test_only_once_however_often_asked(state, db, calls):
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    await finishing.finish(state)
    assert len(calls) == 1


async def test_hands_over_what_meta_s_window_said(state, db, calls):
    register(state)
    relay.remember_session(state, "org:1", {"waba_id": "1", "phone_number_id": "2"})
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert calls[0].session == {"waba_id": "1", "phone_number_id": "2"}


async def test_meta_s_own_error_is_the_outcome(state, db, calls):
    register(state)
    relay.deliver(state, None, "You cancelled")
    await finishing.finish(state)
    assert calls == []
    assert relay.status(state, "org:1") == {"status": relay.FAILED, "error": "You cancelled"}


async def test_the_customer_s_reason_when_it_fails(state, db, monkeypatch):
    monkeypatch.setattr(finishing, "_finishers", {})

    async def refuse(db, login):
        raise HTTPException(status_code=400, detail="That number is already connected")
    finishing.register_finisher("test", refuse, channel="whatsapp")
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert relay.status(state, "org:1") == {"status": relay.FAILED, "error": "That number is already connected"}
    assert db.closed == [db]


async def test_no_internals_when_it_breaks(state, db, monkeypatch):
    monkeypatch.setattr(finishing, "_finishers", {})

    async def broken(db, login):
        raise RuntimeError("secret internals")
    finishing.register_finisher("test", broken, channel="whatsapp")
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert relay.status(state, "org:1") == {"status": relay.FAILED, "error": finishing.NOT_CONNECTED}


async def test_an_unknown_finisher_or_workspace_fails_plainly(state, db, calls):
    register(state, finisher="gone")
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert relay.status(state, "org:1") == {"status": relay.FAILED, "error": finishing.NOT_CONNECTED}

    other = str(uuid.uuid4())
    db.get.return_value = None
    register(other)
    relay.deliver(other, "CODE", None)
    await finishing.finish(other)
    assert relay.status(other, "org:1") == {"status": relay.FAILED, "error": finishing.NOT_CONNECTED}
    assert calls == []


async def test_gives_the_page_a_moment_to_name_the_number(state, db, calls, waits, monkeypatch):
    register(state)
    relay.deliver(state, "CODE", None)

    async def page_tells_meanwhile(seconds):
        waits.append(seconds)
        relay.remember_session(state, "org:1", {"waba_id": "1", "phone_number_id": "2"})
    monkeypatch.setattr(finishing.asyncio, "sleep", page_tells_meanwhile)
    await finishing.finish(state)
    assert waits == [finishing.SESSION_GRACE_SECONDS]
    assert calls[0].session == {"waba_id": "1", "phone_number_id": "2"}


async def test_no_wait_once_named_or_for_other_channels(state, db, calls, waits):
    register(state)
    relay.remember_session(state, "org:1", {"waba_id": "1"})
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)

    other = str(uuid.uuid4())
    finishing.register_finisher("pages", calls_into(calls), channel="messenger")
    register(other, finisher="pages")
    relay.deliver(other, "CODE", None)
    await finishing.finish(other)
    assert waits == []
    assert len(calls) == 2


async def test_a_finish_lost_on_the_way_runs_again_once_its_claim_lapses(state, db, calls):
    register(state)
    relay.deliver(state, "CODE", None)
    # Claimed by a finish the server lost (restarted mid-way): nothing saved
    assert relay.claim(state)
    await finishing.finish(state)
    assert calls == []
    assert relay.status(state, "org:1") == {"status": relay.FINISHING}

    oauth_state.pop_state("meta_signup_claim", state)
    await finishing.finish(state)
    assert len(calls) == 1
    assert relay.status(state, "org:1")["status"] == relay.CONNECTED


async def test_a_finished_login_is_not_finished_again(state, db, calls):
    # A callback replayed after the claim lapsed (a link scanner, much later)
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    oauth_state.pop_state("meta_signup_claim", state)
    await finishing.finish(state)
    assert len(calls) == 1


async def test_the_first_outcome_stands(state):
    relay.save_outcome(state, {"status": relay.CONNECTED})
    relay.save_outcome(state, {"status": relay.FAILED, "error": "code used"})
    register(state)
    assert relay.status(state, "org:1") == {"status": relay.CONNECTED}


def calls_into(seen):
    async def finish(db, login):
        seen.append(login)
        return {"status": relay.CONNECTED}
    return finish


async def test_a_failure_is_logged_for_the_operator_with_its_reason(state, db, monkeypatch):
    monkeypatch.setattr(finishing, "_finishers", {})
    alerts = []

    async def alert(organization_id, channel, path, reason):
        alerts.append((organization_id, channel, path, reason))
    monkeypatch.setattr(finishing, "signup_failed", alert)

    async def refuse(db, login):
        raise HTTPException(status_code=400, detail="Meta didn't give us a number.")
    finishing.register_finisher("test", refuse, channel="whatsapp")
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert alerts == [(ORG_ID, "whatsapp", "server:test", "Meta didn't give us a number.")]


async def test_a_signup_for_several_numbers_ends_on_the_choice(state, db, monkeypatch):
    from app.services.whatsapp_number_pick import NumberChoice, PICK_NUMBER, _STATE
    monkeypatch.setattr(finishing, "_finishers", {})
    numbers = [{"id": "11", "number": "+1 555", "name": "A", "account": "", "status": "ready", "name_in_review": False}]

    async def several(db, login):
        raise NumberChoice("pick-1", numbers)
    finishing.register_finisher("test", several, channel="whatsapp")
    register(state)
    relay.deliver(state, "CODE", None)
    await finishing.finish(state)
    assert relay.status(state, "org:1") == {"status": PICK_NUMBER, "pick_id": "pick-1", "numbers": numbers}
    # Choosing ends this login (meta_signup_relay.settle_choice)
    assert oauth_state.peek_state(_STATE, "pick-1") == state


async def test_a_token_got_without_the_code_finishes_the_login(state, db, calls):
    from app.api.channels.meta import signup_access_token
    register(state)
    assert await finishing.finish_with_token(state, "BUSINESS_TOKEN")
    [login] = calls
    assert login.code.startswith(relay.HELD_PREFIX)
    # Every finisher redeems it as it would a code
    assert await signup_access_token(login.code, login.redirect_uri) == "BUSINESS_TOKEN"
    assert relay.status(state, "org:1") == {"status": relay.CONNECTED, "account": {"id": "acc"}}


async def test_a_login_that_heard_back_is_left_to_its_code(state, db, calls):
    register(state)
    relay.deliver(state, "CODE", None)
    assert not await finishing.finish_with_token(state, "BUSINESS_TOKEN")
    assert calls == []


async def test_a_login_that_ended_is_not_finished_again(state, db, calls):
    register(state)
    relay.save_outcome(state, {"status": relay.FAILED, "error": "x"})
    assert not await finishing.finish_with_token(state, "BUSINESS_TOKEN")
    assert calls == []


async def test_nothing_runs_when_the_token_cannot_be_held(state, db, calls, monkeypatch):
    register(state)
    monkeypatch.setattr(relay, "hold_token", lambda token: None)
    assert not await finishing.finish_with_token(state, "BUSINESS_TOKEN")
    assert calls == [] and relay.result_for(state) is None


async def test_its_window_coming_back_meanwhile_wins(state, db, calls, monkeypatch):
    register(state)
    held = relay.hold_token

    def code_lands_first(token):
        relay.deliver(state, "CODE", None)
        return held(token)
    monkeypatch.setattr(relay, "hold_token", code_lands_first)
    assert not await finishing.finish_with_token(state, "BUSINESS_TOKEN")
    assert calls == []
    # The token isn't left behind
    assert not [key for key in oauth_state._fallback if key[0] == relay._HELD]
