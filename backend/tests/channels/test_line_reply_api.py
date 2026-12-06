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

"""LINE replies go out free through the Reply API while the customer's
message is fresh, and as a push otherwise."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import BackgroundTasks

from app.api.webhooks import line as line_webhook
from app.channels import line_reply_tokens
from app.channels.line import LineAdapter
from app.channels.line_reply_tokens import REPLY_TOKEN_WINDOW_SECONDS
from app.models.channels import ChannelType

ACCOUNT_ID = "acct-1"
USER_ID = "Ucust9"


class FakeRedis:
    """Just the Redis calls the token store makes, with a clock to expire keys."""

    def __init__(self):
        self.now = 0.0
        self.values = {}

    def set(self, key, value, ex):
        self.values[key] = (value, self.now + ex)

    def get(self, key):
        value, expires = self.values.get(key, (None, 0))
        return value if self.now < expires else None

    def delete(self, key):
        self.values.pop(key, None)

    def ttl(self, key):
        return self.values[key][1] - self.now

    def pipeline(self):
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, redis):
        self.redis, self.calls = redis, []

    def get(self, key):
        self.calls.append(lambda: self.redis.get(key))

    def delete(self, key):
        self.calls.append(lambda: self.redis.delete(key))

    def execute(self):
        return [call() for call in self.calls]


class BrokenRedis:
    def set(self, *args, **kwargs):
        raise ConnectionError("redis down")

    def pipeline(self):
        raise ConnectionError("redis down")


@pytest.fixture
def redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(line_reply_tokens, "get_redis", lambda: fake)
    return fake


def _sent_now():
    return datetime.now(timezone.utc)


def _response(status, body=None):
    return MagicMock(status_code=status, json=lambda: body or {})


@pytest.fixture
def line_api(monkeypatch):
    """LINE's API, answering each endpoint with the response set for it."""
    monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_access_token": "tok"})
    api = SimpleNamespace(responses={"reply": _response(200), "push": _response(200)},
                          errors={}, calls=[])

    async def post(url, headers, json):
        endpoint = url.rsplit("/", 1)[-1]
        api.calls.append((endpoint, headers, json))
        if endpoint in api.errors:
            raise api.errors[endpoint]
        return api.responses[endpoint]

    monkeypatch.setattr("app.channels.line._get_http_client", lambda: MagicMock(post=post))
    api.endpoints = lambda: [call[0] for call in api.calls]
    return api


def _account():
    return MagicMock(id=ACCOUNT_ID)


def _conversation():
    return MagicMock(external_conversation_id=USER_ID)


async def _remember(token, sent_at=None):
    await line_reply_tokens.remember(ACCOUNT_ID, USER_ID, token, sent_at or _sent_now())


class TestTokenStore:
    @pytest.mark.asyncio
    async def test_a_token_is_taken_once(self, redis):
        await _remember("rt-1")
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) == "rt-1"
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) is None

    @pytest.mark.asyncio
    async def test_a_newer_message_replaces_the_token(self, redis):
        await _remember("rt-old")
        await _remember("rt-new")
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) == "rt-new"

    @pytest.mark.asyncio
    async def test_tokens_are_kept_per_account_and_customer(self, redis):
        await _remember("rt-1")
        assert await line_reply_tokens.take(ACCOUNT_ID, "Uother") is None
        assert await line_reply_tokens.take("acct-2", USER_ID) is None
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) == "rt-1"

    @pytest.mark.asyncio
    async def test_the_window_counts_from_when_line_sent_the_event(self, redis):
        now = 1_000_000.0
        sent_at = datetime.fromtimestamp(now - 20, tz=timezone.utc)
        await line_reply_tokens.remember(ACCOUNT_ID, USER_ID, "rt-1", sent_at, now=now)
        key = line_reply_tokens._key(ACCOUNT_ID, USER_ID)
        assert redis.ttl(key) == REPLY_TOKEN_WINDOW_SECONDS - 20

    @pytest.mark.asyncio
    async def test_an_event_older_than_the_window_is_not_kept(self, redis):
        stale = _sent_now() - timedelta(seconds=REPLY_TOKEN_WINDOW_SECONDS)
        await _remember("rt-stale", stale)
        assert redis.values == {}

    @pytest.mark.asyncio
    async def test_without_a_send_time_the_whole_window_applies(self, redis):
        await line_reply_tokens.remember(ACCOUNT_ID, USER_ID, "rt-1", None)
        assert redis.ttl(line_reply_tokens._key(ACCOUNT_ID, USER_ID)) == REPLY_TOKEN_WINDOW_SECONDS

    @pytest.mark.asyncio
    async def test_a_send_time_ahead_of_our_clock_gets_no_more_than_the_window(self, redis):
        await _remember("rt-1", _sent_now() + timedelta(seconds=30))
        assert redis.ttl(line_reply_tokens._key(ACCOUNT_ID, USER_ID)) == REPLY_TOKEN_WINDOW_SECONDS

    @pytest.mark.asyncio
    async def test_an_expired_token_is_gone(self, redis):
        await _remember("rt-1")
        redis.now += REPLY_TOKEN_WINDOW_SECONDS
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) is None

    @pytest.mark.asyncio
    async def test_nothing_is_kept_without_a_token_or_customer(self, redis):
        await line_reply_tokens.remember(ACCOUNT_ID, USER_ID, None, _sent_now())
        await line_reply_tokens.remember(ACCOUNT_ID, USER_ID, "", _sent_now())
        await line_reply_tokens.remember(ACCOUNT_ID, "", "rt-1", _sent_now())
        assert redis.values == {}

    @pytest.mark.asyncio
    async def test_without_redis_nothing_is_kept(self, monkeypatch):
        monkeypatch.setattr(line_reply_tokens, "get_redis", lambda: None)
        await _remember("rt-1")
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) is None

    @pytest.mark.asyncio
    async def test_a_redis_failure_never_raises(self, monkeypatch):
        monkeypatch.setattr(line_reply_tokens, "get_redis", lambda: BrokenRedis())
        await _remember("rt-1")
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) is None


class TestParseInbound:
    def _payload(self, **event):
        return {"destination": "Ubot1", "events": [{
            "type": "message",
            "timestamp": 1720000000000,
            "source": {"type": "user", "userId": USER_ID},
            "message": {"type": "text", "id": "m1", "text": "hi"},
            **event,
        }]}

    def test_the_reply_token_is_carried(self):
        [message] = LineAdapter().parse_inbound(self._payload(replyToken="rt-1"))
        assert message.reply_token == "rt-1"

    @pytest.mark.parametrize("chat", [{"type": "group", "groupId": "Cgroup1"},
                                      {"type": "room", "roomId": "Rroom1"}])
    def test_a_group_or_room_token_is_not_kept(self, chat):
        """Replying with it would post the answer for the whole group to see."""
        payload = self._payload(replyToken="rt-1", source={**chat, "userId": USER_ID})
        [message] = LineAdapter().parse_inbound(payload)
        assert message.reply_token is None

    def test_an_event_without_a_token_has_none(self):
        [message] = LineAdapter().parse_inbound(self._payload())
        assert message.reply_token is None


class TestSendText:
    @pytest.mark.asyncio
    async def test_a_fresh_token_answers_through_the_reply_api(self, redis, line_api):
        await _remember("rt-1")
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert result.ok
        assert line_api.endpoints() == ["reply"]
        _, headers, body = line_api.calls[0]
        assert headers == {"Authorization": "Bearer tok"}
        assert body == {"replyToken": "rt-1", "messages": [{"type": "text", "text": "hello"}]}

    @pytest.mark.asyncio
    async def test_without_a_token_it_pushes(self, redis, line_api):
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert result.ok
        assert line_api.endpoints() == ["push"]
        assert line_api.calls[0][2] == {"to": USER_ID, "messages": [{"type": "text", "text": "hello"}]}

    @pytest.mark.asyncio
    async def test_an_expired_token_pushes(self, redis, line_api):
        await _remember("rt-1")
        redis.now += REPLY_TOKEN_WINDOW_SECONDS
        await LineAdapter().send_text(_account(), _conversation(), "hello")
        assert line_api.endpoints() == ["push"]

    @pytest.mark.asyncio
    async def test_a_token_answers_one_send_and_the_next_pushes(self, redis, line_api):
        adapter = LineAdapter()
        await adapter.send_text(_account(), _conversation(), "first")
        assert line_api.endpoints() == ["push"]

        line_api.calls.clear()
        await _remember("rt-1")
        await adapter.send_text(_account(), _conversation(), "first")
        await adapter.send_text(_account(), _conversation(), "second")
        assert line_api.endpoints() == ["reply", "push"]

    @pytest.mark.asyncio
    async def test_a_refused_token_still_delivers_by_push(self, redis, line_api):
        line_api.responses["reply"] = _response(400, {"message": "Invalid reply token"})
        await _remember("rt-1")

        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert result.ok
        assert line_api.endpoints() == ["reply", "push"]
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [httpx.ConnectError("unreachable"),
                                       httpx.ConnectTimeout("unreachable"),
                                       httpx.PoolTimeout("busy")])
    async def test_a_reply_that_never_left_still_delivers_by_push(self, redis, line_api, error):
        line_api.errors["reply"] = error
        await _remember("rt-1")

        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert result.ok
        assert line_api.endpoints() == ["reply", "push"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [httpx.ReadTimeout("slow"), httpx.RemoteProtocolError("cut")])
    async def test_a_reply_that_may_have_reached_line_is_not_pushed_again(self, redis, line_api, error):
        """Pushing after an unclear failure could send the answer twice."""
        line_api.errors["reply"] = error
        await _remember("rt-1")

        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert (result.ok, result.error) == (False, str(error))
        assert line_api.endpoints() == ["reply"]

    @pytest.mark.asyncio
    async def test_an_unclear_failure_without_a_message_names_its_type(self, redis, line_api):
        line_api.errors["reply"] = httpx.ReadTimeout("")
        await _remember("rt-1")
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")
        assert (result.ok, result.error) == (False, "ReadTimeout")

    @pytest.mark.asyncio
    async def test_push_errors_are_reported_after_a_refused_reply(self, redis, line_api):
        line_api.responses["reply"] = _response(401, {"message": "Authentication failed"})
        line_api.responses["push"] = _response(401, {"message": "Authentication failed"})
        await _remember("rt-1")

        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert (result.ok, result.error) == (False, "Authentication failed")

    @pytest.mark.asyncio
    async def test_push_errors_without_a_message_name_the_status(self, redis, line_api):
        line_api.responses["push"] = MagicMock(status_code=500, json=MagicMock(side_effect=ValueError))
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")
        assert (result.ok, result.error) == (False, "HTTP 500")

    @pytest.mark.asyncio
    async def test_a_push_network_error_is_reported(self, redis, line_api):
        line_api.errors["push"] = httpx.ConnectError("unreachable")
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")
        assert (result.ok, result.error) == (False, "unreachable")

    @pytest.mark.asyncio
    async def test_redis_down_pushes(self, monkeypatch, line_api):
        monkeypatch.setattr(line_reply_tokens, "get_redis", lambda: BrokenRedis())
        result = await LineAdapter().send_text(_account(), _conversation(), "hello")
        assert result.ok
        assert line_api.endpoints() == ["push"]

    @pytest.mark.asyncio
    async def test_a_token_needing_reconnect_leaves_the_reply_token_unused(self, redis, line_api, monkeypatch):
        monkeypatch.setattr("app.channels.line.credentials",
                            lambda a: {"channel_access_token": "tok​"})
        await _remember("rt-1")

        result = await LineAdapter().send_text(_account(), _conversation(), "hello")

        assert (result.ok, result.auth_failed) == (False, True)
        assert line_api.calls == []
        assert await line_reply_tokens.take(ACCOUNT_ID, USER_ID) == "rt-1"


class TestWebhookKeepsTokens:
    """The token is kept by a background task queued ahead of the answer, so
    the webhook answers LINE at once even when Redis is slow."""

    def _request(self, events):
        payload = {"destination": "Ubot1", "events": events}
        return MagicMock(body=AsyncMock(return_value=b"{}"),
                         json=AsyncMock(return_value=payload),
                         headers={"x-line-signature": "sig"})

    def _event(self, message_id, token):
        return {"type": "message", "replyToken": token,
                "timestamp": int(_sent_now().timestamp() * 1000),
                "source": {"type": "user", "userId": USER_ID},
                "message": {"type": "text", "id": message_id, "text": "hi"}}

    @pytest.fixture
    def webhook(self, monkeypatch, redis):
        account = MagicMock(id=uuid4(), channel_type=ChannelType.LINE.value)
        monkeypatch.setattr(line_webhook, "ChannelAccountRepository",
                            lambda db: MagicMock(get_by_id=lambda _id: account))
        monkeypatch.setattr(LineAdapter, "verify_webhook", AsyncMock(return_value=True))
        seen = set()

        def duplicate(channel, key):
            if key in seen:
                return True
            seen.add(key)
            return False

        monkeypatch.setattr(line_webhook, "is_duplicate_message", duplicate)
        account.answered = []

        async def answer(account_id, inbound):
            # What the answer would find when it sends
            account.answered.append(await line_reply_tokens.take(account_id, USER_ID))

        monkeypatch.setattr(line_webhook, "process_channel_message", answer)
        return account

    async def _deliver(self, webhook, *events):
        tasks = BackgroundTasks()
        await line_webhook.line_webhook(webhook.id, self._request(list(events)), tasks, db=MagicMock())
        return tasks

    @pytest.mark.asyncio
    async def test_the_token_is_kept_after_the_response_and_before_the_answer(self, webhook, redis):
        tasks = await self._deliver(webhook, self._event("m1", "rt-1"))
        assert redis.values == {}   # nothing done before LINE gets its 200

        await tasks()

        assert webhook.answered == ["rt-1"]

    @pytest.mark.asyncio
    async def test_a_redelivered_message_is_neither_kept_nor_answered_again(self, webhook):
        await (await self._deliver(webhook, self._event("m1", "rt-1")))()
        await (await self._deliver(webhook, self._event("m1", "rt-again")))()

        assert webhook.answered == ["rt-1"]
        assert await line_reply_tokens.take(webhook.id, USER_ID) is None
