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

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api import widget_actions, widget_chat, widget_feedback, widget_history, widget_journeys, widget_suggestions
from app.core.socketio import sio
from app.services import public_rate_limit, socket_rate_limit, widget_event_limit
from app.services.widget_event_limit import EVENTS_PER_MINUTE, JOURNEY_SYNC_EVENTS, PAGE_CONTEXT_EVENTS, allow_widget_event
from app.services.widget_reply import WIDGET_NAMESPACE

VISITOR_IP = "203.0.113.7"
DAILY_LIMIT = 3
SESSION = {
    "widget_id": "w", "org_id": "o", "agent_id": "a", "customer_id": "c", "session_id": "s",
    "enable_rate_limiting": True, "overall_limit_per_ip": DAILY_LIMIT, "requests_per_sec": 100,
}

# What the widget sends by itself as a visitor browses, and reads of past chats
BROWSING_EVENTS = {
    "journey_sync": {"url": "https://shop.example/"},
    "journey_start": {"key": "tour"},
    "journey_skip": {},
    "journey_dismiss": {},
    "set_context": {"context": {"plan": "free"}},
    "actions_available": {"names": ["open_page"], "host_origin": "https://shop.example"},
    "action_approved": {"call_id": "x"},
    "page_suggestions": {"url": "https://shop.example/"},
    "get_chat_history": None,
    "get_workflow_state": None,
    "list_conversations": {},
    "get_conversation": {"id": "x"},
    "search_conversations": {"q": "order"},
    "continue_conversation": {"id": "x"},
}
# What a visitor does in the chat
CHAT_EVENTS = {
    "chat", "submit_form", "submit_contact_info", "submit_rating", "proceed_workflow",
    "message_feedback", "action_result", "app_event",
}
HANDLER_MODULES = (widget_actions, widget_chat, widget_feedback, widget_history, widget_journeys, widget_suggestions)


class FakeRedis:
    """The few commands the two limiters use, counting in a dict."""

    def __init__(self):
        self.counts = {}

    def get(self, key):
        return self.counts.get(key)

    def set(self, key, value, nx=False, ex=None):
        if not (nx and key in self.counts):
            self.counts[key] = value

    def setex(self, key, _seconds, value):
        self.counts[key] = value

    def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def eval(self, _script, _numkeys, key, _seconds):
        return self.incr(key)

    def ttl(self, _key):
        return 1

    def chat_keys(self):
        return [key for key in self.counts if key.startswith(("overall:", "rate:"))]


@pytest.fixture
def redis():
    fake = FakeRedis()
    with patch.object(socket_rate_limit, "redis_client", fake), \
         patch.object(socket_rate_limit.settings, "REDIS_ENABLED", True):
        yield fake


@pytest.fixture
def socket(monkeypatch):
    """The visitor's socket, on an agent with rate limiting on. No handler reaches a database."""
    mock = MagicMock()
    mock.get_session = AsyncMock(return_value=dict(SESSION))
    mock.save_session = AsyncMock()
    mock.emit = AsyncMock()
    mock.get_environ.return_value = {"HTTP_X_FORWARDED_FOR": VISITOR_IP}
    mock.no_database = AsyncMock(side_effect=RuntimeError("no database in this test"))
    for module in (*HANDLER_MODULES, socket_rate_limit):
        monkeypatch.setattr(module, "sio", mock)
        if hasattr(module, "session_off_loop"):
            monkeypatch.setattr(module, "session_off_loop", mock.no_database)
    return mock


async def _send(event, data=None):
    data = data or BROWSING_EVENTS[event]
    args = ("sid",) if data is None else ("sid", data)
    try:
        await sio.handlers[WIDGET_NAMESPACE][event](*args)
    except RuntimeError:
        pass  # got past its limit, to the database this test doesn't have


def _is_chat_limited(event):
    return hasattr(sio.handlers[WIDGET_NAMESPACE][event], "__wrapped__")


@pytest.mark.asyncio
@pytest.mark.parametrize("event", BROWSING_EVENTS)
async def test_browsing_never_uses_the_chat_allowance(redis, socket, event):
    for _ in range(DAILY_LIMIT + 1):
        await _send(event)
    assert redis.chat_keys() == []


@pytest.mark.asyncio
async def test_a_visitor_who_browsed_still_gets_their_whole_daily_allowance(redis, socket):
    reached = AsyncMock()
    chat = socket_rate_limit.socket_rate_limit(namespace=WIDGET_NAMESPACE)(reached)
    for event in BROWSING_EVENTS:
        await _send(event)
    socket.emit.reset_mock()
    for _ in range(DAILY_LIMIT + 1):
        await chat("sid", {"message": "hi"})
    assert reached.await_count == DAILY_LIMIT
    event, error = socket.emit.await_args.args
    assert event == "error" and "Daily request limit reached" in error["error"]


@pytest.mark.parametrize("event", sorted(CHAT_EVENTS))
def test_what_a_visitor_does_in_the_chat_is_still_limited(event):
    assert _is_chat_limited(event)


@pytest.mark.asyncio
async def test_journey_sync_over_its_limit_is_dropped_quietly(redis, socket):
    for _ in range(EVENTS_PER_MINUTE):
        await _send("journey_sync")
    assert socket.no_database.await_count == EVENTS_PER_MINUTE
    socket.emit.reset_mock()
    await _send("journey_sync")
    assert socket.no_database.await_count == EVENTS_PER_MINUTE
    socket.emit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["journey_start", "set_context", "actions_available", "action_approved",
                                   "get_chat_history", "get_workflow_state"])
async def test_every_page_event_has_a_limit_and_no_error(redis, socket, event):
    with patch.object(widget_event_limit, "allow_request", return_value=False):
        await _send(event)
    socket.no_database.assert_not_awaited()
    socket.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_page_syncs_over_their_limit_never_cost_a_finished_step(redis, socket):
    for _ in range(EVENTS_PER_MINUTE + 1):
        await _send("journey_sync")
    socket.no_database.reset_mock()
    for event, data in (("journey_sync", {"event": "invoice_sent"}), ("journey_skip", None)):
        await _send(event, data)
    assert socket.no_database.await_count == 2


@pytest.mark.asyncio
async def test_the_newest_page_context_is_kept_over_the_limit(redis, socket):
    with patch.object(widget_event_limit, "allow_request", return_value=False):
        await _send("set_context", {"context": {"step": "last"}})
    assert socket.save_session.await_args.args[1]["host_context"] == {"step": "last"}


def test_limits_are_per_conversation_and_per_kind_of_event(redis):
    assert allow_widget_event({"session_id": "one"}, JOURNEY_SYNC_EVENTS, 1)
    assert not allow_widget_event({"session_id": "one"}, JOURNEY_SYNC_EVENTS, 1)
    assert allow_widget_event({"session_id": "one"}, PAGE_CONTEXT_EVENTS, 1)
    assert allow_widget_event({"session_id": "two"}, JOURNEY_SYNC_EVENTS, 1)


def test_the_limit_holds_without_redis(monkeypatch):
    monkeypatch.setattr(public_rate_limit, "_redis_client", lambda: None)
    monkeypatch.setattr(public_rate_limit, "_local_counts", {})
    assert allow_widget_event({"session_id": "one"}, JOURNEY_SYNC_EVENTS, 1)
    assert not allow_widget_event({"session_id": "one"}, JOURNEY_SYNC_EVENTS, 1)
