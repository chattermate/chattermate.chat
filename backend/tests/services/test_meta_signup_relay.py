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

A Meta login's result carried through the server (services/meta_signup_relay).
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


def test_the_registering_owner_takes_the_result_once(state):
    assert relay.register(state, "shop:1", back="https://x.myshopify.com/admin/apps/k")
    assert relay.deliver(state, "CODE", None) == "https://x.myshopify.com/admin/apps/k"
    assert relay.take(state, "shop:1") == {"code": "CODE", "error": None}
    assert relay.take(state, "shop:1") is None


def test_nothing_to_take_until_it_is_back(state):
    relay.register(state, "shop:1")
    assert relay.take(state, "shop:1") is None
    relay.deliver(state, None, "Cancelled")
    assert relay.take(state, "shop:1") == {"code": None, "error": "Cancelled"}


def test_another_owner_never_takes_it(state):
    relay.register(state, "shop:1")
    relay.deliver(state, "CODE", None)
    assert relay.take(state, "shop:2") is None
    # Still there for its owner
    assert relay.take(state, "shop:1") == {"code": "CODE", "error": None}


def test_a_state_already_registered_by_another_owner_is_refused(state):
    assert relay.register(state, "shop:1")
    assert not relay.register(state, "shop:2")
    # The same owner asking again is fine
    assert relay.register(state, "shop:1")


def test_a_result_delivered_before_the_login_is_registered_is_kept(state):
    assert relay.deliver(state, "CODE", None) is None
    relay.register(state, "shop:1")
    assert relay.take(state, "shop:1") == {"code": "CODE", "error": None}


def test_an_unregistered_result_is_nobodys(state):
    relay.deliver(state, "CODE", None)
    assert relay.take(state, "shop:1") is None


def test_the_first_delivery_wins(state):
    relay.register(state, "shop:1")
    relay.deliver(state, "REAL", None)
    relay.deliver(state, "FORGED", None)
    assert relay.take(state, "shop:1") == {"code": "REAL", "error": None}


def test_it_expires_with_the_code(state, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(oauth_state.time, "time", lambda: now)
    relay.register(state, "shop:1")
    relay.deliver(state, "CODE", None)
    now += relay.RELAY_TTL_SECONDS + 1
    assert relay.take(state, "shop:1") is None


def test_a_storage_failure_reads_as_nothing(state, monkeypatch):
    def broken(*args, **kwargs):
        raise ConnectionError("redis down")
    monkeypatch.setattr(relay, "store_state", broken)
    monkeypatch.setattr(relay, "peek_state", broken)
    assert relay.register(state, "shop:1") is False
    assert relay.deliver(state, "CODE", None) is None
    assert relay.take(state, "shop:1") is None


def test_a_long_signup_still_comes_back(state, monkeypatch):
    # Past the OAuth states' ten minutes: verifying the number can take a while
    now = 1_000_000.0
    monkeypatch.setattr(oauth_state.time, "time", lambda: now)
    relay.register(state, "shop:1")
    now += 20 * 60
    relay.deliver(state, "CODE", None)
    now += 5 * 60
    assert relay.take(state, "shop:1") == {"code": "CODE", "error": None}

