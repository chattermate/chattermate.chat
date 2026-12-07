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

import hashlib
import hmac
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

import app.api.webhooks.slack as slack_webhook
import app.services.slack_events as slack_events
from app.api.webhooks.slack import _handle_lifecycle_event
from app.channels import get_adapter
from app.channels.slack import (
    DM_THREADS_SETTING,
    SlackAdapter,
    build_home_view,
    dm_threads_enabled,
    verify_slack_signature,
)
from app.core.config import settings


def make_event(event: dict, team_id="T111", event_id="Ev1"):
    return {"type": "event_callback", "team_id": team_id, "event_id": event_id, "event": event}


MENTION_EVENT = make_event({
    "type": "app_mention",
    "user": "U42",
    "text": "<@UBOT> what are your opening hours?",
    "channel": "C9",
    "ts": "1720000000.000100",
})

DM_EVENT = make_event({
    "type": "message",
    "channel_type": "im",
    "user": "U42",
    "text": "hello there",
    "channel": "D7",
    "ts": "1720000001.000200",
})


@pytest.fixture
def adapter():
    return SlackAdapter()


def test_registry_resolves_slack():
    assert isinstance(get_adapter("slack"), SlackAdapter)


def test_parse_mention_threads_conversation(adapter):
    messages = adapter.parse_inbound(MENTION_EVENT)
    assert len(messages) == 1
    m = messages[0]
    assert m.external_account_id == "T111"
    assert m.external_conversation_id == "C9:1720000000.000100"
    assert m.text == "what are your opening hours?"  # mention stripped
    assert m.external_message_id == "Ev1"


def test_parse_mention_reply_keeps_thread(adapter):
    payload = make_event({**MENTION_EVENT["event"], "thread_ts": "1719990000.000001"})
    m = adapter.parse_inbound(payload)[0]
    assert m.external_conversation_id == "C9:1719990000.000001"


def test_parse_dm_uses_channel_as_conversation(adapter):
    m = adapter.parse_inbound(DM_EVENT)[0]
    assert m.external_conversation_id == "D7"
    assert m.text == "hello there"


def test_bot_and_subtype_events_ignored(adapter):
    assert adapter.parse_inbound(make_event({**DM_EVENT["event"], "bot_id": "B1"})) == []
    assert adapter.parse_inbound(make_event({**DM_EVENT["event"], "subtype": "message_changed"})) == []
    assert adapter.parse_inbound(make_event({"type": "reaction_added"})) == []


def test_split_conversation():
    assert SlackAdapter._split_conversation("C9:123.456") == ("C9", "123.456")
    assert SlackAdapter._split_conversation("D7") == ("D7", None)


def test_format_outbound_mrkdwn(adapter):
    assert adapter.format_outbound("**bold** text") == "*bold* text"


class TestLifecycleEvents:
    """app_uninstalled / tokens_revoked must drop the workspace's credentials,
    but only when it's really our bot token that died."""

    @pytest.fixture
    def repo(self):
        repo = MagicMock()
        repo.get_by_external_id.return_value = MagicMock(name="account")
        repo.delete.return_value = True
        return repo

    def test_uninstall_deletes_account(self, repo):
        _handle_lifecycle_event(make_event({"type": "app_uninstalled"}), repo)
        repo.get_by_external_id.assert_called_once_with("slack", "T111")
        repo.delete.assert_called_once()

    def test_bot_token_revoked_deletes_account(self, repo):
        payload = make_event({"type": "tokens_revoked", "tokens": {"bot": ["B123"]}})
        _handle_lifecycle_event(payload, repo)
        repo.delete.assert_called_once()

    def test_user_token_revoke_keeps_account(self, repo):
        """We only ever store a bot token — a user-token revoke leaves the
        workspace working, so deleting it would disconnect a healthy install."""
        payload = make_event({"type": "tokens_revoked", "tokens": {"oauth": ["U123"]}})
        _handle_lifecycle_event(payload, repo)
        repo.delete.assert_not_called()

    def test_unknown_team_is_noop(self, repo):
        repo.get_by_external_id.return_value = None
        _handle_lifecycle_event(make_event({"type": "app_uninstalled"}), repo)
        repo.delete.assert_not_called()

    def test_missing_team_id_is_noop(self, repo):
        payload = make_event({"type": "app_uninstalled"}, team_id="")
        _handle_lifecycle_event(payload, repo)
        repo.get_by_external_id.assert_not_called()
        repo.delete.assert_not_called()

    def test_failed_delete_does_not_raise(self, repo):
        """delete() reports failure by returning False; Slack still needs a 200."""
        repo.delete.return_value = False
        _handle_lifecycle_event(make_event({"type": "app_uninstalled"}), repo)
        repo.delete.assert_called_once()

    def test_lifecycle_events_are_not_messages(self, adapter):
        """They must stay out of the message path — parse_inbound yields nothing,
        which is why the route resolves the team off the envelope instead."""
        assert adapter.parse_inbound(make_event({"type": "app_uninstalled"})) == []
        assert adapter.parse_inbound(make_event({"type": "tokens_revoked"})) == []


class TestSignature:
    def _sign(self, body: bytes, secret: str, ts: str) -> str:
        return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()

    def test_valid(self, monkeypatch):
        monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "sek")
        ts = str(int(time.time()))
        body = b'{"type":"event_callback"}'
        headers = {"x-slack-request-timestamp": ts,
                   "x-slack-signature": self._sign(body, "sek", ts)}
        assert verify_slack_signature(headers, body) is True

    def test_wrong_secret_or_missing(self, monkeypatch):
        monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "sek")
        ts = str(int(time.time()))
        body = b"{}"
        assert verify_slack_signature(
            {"x-slack-request-timestamp": ts,
             "x-slack-signature": self._sign(body, "other", ts)}, body) is False
        assert verify_slack_signature({}, body) is False

    def test_replay_rejected(self, monkeypatch):
        monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "sek")
        old_ts = str(int(time.time()) - 3600)
        body = b"{}"
        headers = {"x-slack-request-timestamp": old_ts,
                   "x-slack-signature": self._sign(body, "sek", old_ts)}
        assert verify_slack_signature(headers, body) is False

    def test_unconfigured_secret_fails_closed(self, monkeypatch):
        monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "")
        assert verify_slack_signature({"x-slack-request-timestamp": "1",
                                       "x-slack-signature": "v0=x"}, b"{}") is False


class TestSlackProfileAndTyping:
    @pytest.mark.asyncio
    async def test_fetch_profile_resolves_real_name(self, adapter, monkeypatch):
        from unittest.mock import AsyncMock, MagicMock
        acc = MagicMock()
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        monkeypatch.setattr("app.channels.slack.slack_api", AsyncMock(return_value={
            "ok": True, "user": {"real_name": "Ada Lovelace",
                                 "profile": {"display_name": "ada", "email": "ada@acme.com"}}}))
        prof = await adapter.fetch_profile(acc, "U09UPKP7")
        assert prof["name"] == "Ada Lovelace"
        assert prof["email"] == "ada@acme.com"

    @pytest.mark.asyncio
    async def test_fetch_profile_handles_error(self, adapter, monkeypatch):
        from unittest.mock import AsyncMock, MagicMock
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        monkeypatch.setattr("app.channels.slack.slack_api",
                            AsyncMock(return_value={"ok": False, "error": "missing_scope"}))
        assert await adapter.fetch_profile(MagicMock(), "U0") == {}

    @pytest.mark.asyncio
    async def test_typing_placeholder_then_edit(self, adapter, monkeypatch):
        from unittest.mock import AsyncMock, MagicMock
        import app.channels.slack as slk
        acc = MagicMock(); acc.id = "acc1"
        conv = MagicMock(external_conversation_id="D7")
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        calls = []
        async def fake_api(method, token, payload):
            calls.append((method, payload))
            if method == "chat.postMessage":
                return {"ok": True, "ts": "111.222"}
            if method == "chat.update":
                return {"ok": True, "ts": payload["ts"]}
            return {"ok": False}
        monkeypatch.setattr(slk, "slack_api", fake_api)

        await adapter.send_typing(acc, conv)         # posts placeholder
        result = await adapter.send_text(acc, conv, "Here is your answer")  # edits it
        assert result.ok and result.external_message_id == "111.222"
        methods = [m for m, _ in calls]
        assert methods == ["chat.postMessage", "chat.update"]  # not a second post
        # placeholder consumed
        assert slk._typing_placeholders.get(("acc1", "D7")) is None

    @pytest.mark.asyncio
    async def test_placeholder_deleted_when_update_fails(self, adapter, monkeypatch):
        """When chat.update fails, the stale '_typing…_' is deleted and a fresh
        message is posted — no dangling placeholder beside the reply."""
        from unittest.mock import MagicMock
        import app.channels.slack as slk
        acc = MagicMock(); acc.id = "acc9"
        conv = MagicMock(external_conversation_id="D9")
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        calls = []
        async def fake_api(method, token, payload):
            calls.append((method, payload))
            if method == "chat.postMessage":
                return {"ok": True, "ts": "555.666"}
            if method == "chat.update":
                return {"ok": False, "error": "cant_update_message"}
            return {"ok": True}
        monkeypatch.setattr(slk, "slack_api", fake_api)

        await adapter.send_typing(acc, conv)
        result = await adapter.send_text(acc, conv, "The answer")
        methods = [m for m, _ in calls]
        assert methods == ["chat.postMessage", "chat.update", "chat.delete", "chat.postMessage"]
        assert result.ok
        assert slk._typing_placeholders.get(("acc9", "D9")) is None

    def test_prune_placeholders_drops_stale(self, monkeypatch):
        import app.channels.slack as slk
        slk._typing_placeholders.clear()
        slk._typing_placeholders[("a", "c1")] = ("1.1", 1000.0)
        slk._typing_placeholders[("a", "c2")] = ("2.2", 1000.0 + slk._PLACEHOLDER_TTL_SECONDS + 1)
        slk._prune_placeholders(1000.0 + slk._PLACEHOLDER_TTL_SECONDS + 2)
        assert ("a", "c1") not in slk._typing_placeholders  # stale, pruned
        assert ("a", "c2") in slk._typing_placeholders       # fresh, kept
        slk._typing_placeholders.clear()


def test_parse_dm_with_thread_keys_by_thread(adapter):
    """Assistant-sidebar messages are DMs carrying the assistant thread ts — they
    key by thread so the reply posts back into that thread."""
    ev = make_event({"type": "message", "channel_type": "im", "user": "U42",
                     "text": "hi", "channel": "D7", "ts": "1720000002.0003",
                     "thread_ts": "1719999999.0001"})
    m = adapter.parse_inbound(ev)[0]
    assert m.external_conversation_id == "D7:1719999999.0001"


class TestThreadedDms:
    """With dm_threads on, each top-level DM is its own conversation, answered
    in that message's thread; replies in the thread continue it."""

    def test_top_level_dm_opens_its_own_thread(self, adapter):
        m = adapter.parse_inbound(DM_EVENT, thread_dms=True)[0]
        assert m.external_conversation_id == "D7:1720000001.000200"

    def test_reply_in_the_thread_continues_it(self, adapter):
        ev = make_event({**DM_EVENT["event"], "ts": "1720000050.000900",
                         "thread_ts": "1720000001.000200"})
        m = adapter.parse_inbound(ev, thread_dms=True)[0]
        assert m.external_conversation_id == "D7:1720000001.000200"

    def test_next_top_level_dm_is_a_separate_conversation(self, adapter):
        first = adapter.parse_inbound(DM_EVENT, thread_dms=True)[0]
        second = adapter.parse_inbound(
            make_event({**DM_EVENT["event"], "ts": "1720000099.000100"}, event_id="Ev2"),
            thread_dms=True)[0]
        assert first.external_conversation_id != second.external_conversation_id

    def test_off_by_default_keeps_one_dm_conversation(self, adapter):
        assert adapter.parse_inbound(DM_EVENT)[0].external_conversation_id == "D7"

    def test_mentions_are_unchanged(self, adapter):
        m = adapter.parse_inbound(MENTION_EVENT, thread_dms=True)[0]
        assert m.external_conversation_id == "C9:1720000000.000100"

    def test_only_a_top_level_dm_starts_a_thread(self, adapter):
        assert adapter.parse_inbound(DM_EVENT, thread_dms=True)[0].starts_thread
        reply = make_event({**DM_EVENT["event"], "thread_ts": "1720000001.000200"})
        assert not adapter.parse_inbound(reply, thread_dms=True)[0].starts_thread
        assert not adapter.parse_inbound(DM_EVENT)[0].starts_thread
        assert not adapter.parse_inbound(MENTION_EVENT, thread_dms=True)[0].starts_thread

    @pytest.mark.asyncio
    async def test_hint_posted_in_the_new_thread(self, adapter, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock(return_value={"ok": True})
        monkeypatch.setattr(slk, "slack_api", api)
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        inbound = adapter.parse_inbound(DM_EVENT, thread_dms=True)[0]
        conv = MagicMock(external_conversation_id=inbound.external_conversation_id)

        await adapter.on_conversation_started(MagicMock(), conv, inbound)

        method, token, payload = api.await_args.args
        assert method == "chat.postMessage"
        assert payload["channel"] == "D7" and payload["thread_ts"] == "1720000001.000200"
        assert payload["text"] == slk.DM_THREAD_HINT

    @pytest.mark.asyncio
    async def test_no_hint_without_a_new_thread(self, adapter, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock()
        monkeypatch.setattr(slk, "slack_api", api)
        inbound = adapter.parse_inbound(DM_EVENT)[0]
        await adapter.on_conversation_started(MagicMock(), MagicMock(external_conversation_id="D7"), inbound)
        api.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hint_failure_is_swallowed(self, adapter, monkeypatch):
        import app.channels.slack as slk
        monkeypatch.setattr(slk, "slack_api", AsyncMock(side_effect=RuntimeError("down")))
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        inbound = adapter.parse_inbound(DM_EVENT, thread_dms=True)[0]
        conv = MagicMock(external_conversation_id=inbound.external_conversation_id)
        await adapter.on_conversation_started(MagicMock(), conv, inbound)  # no raise

    def test_setting_read_from_the_account(self):
        assert dm_threads_enabled(MagicMock(settings={DM_THREADS_SETTING: True}))
        assert not dm_threads_enabled(MagicMock(settings={}))
        assert not dm_threads_enabled(MagicMock(settings=None))
        assert not dm_threads_enabled(None)


DASH = "https://app.chattermate.chat"


class TestHomeView:
    def test_intro_and_dashboard_link_always_present(self):
        import json
        blob = json.dumps(build_home_view(None, DASH))
        assert "AI customer support" in blob   # what it does, up top
        assert DASH in blob                     # dashboard link
        assert "How to use me" in blob

    def test_no_agent_shows_connect_prompt(self):
        import json
        v = build_home_view(None, DASH)
        assert v["type"] == "home"
        assert "No agent connected" in json.dumps(v)

    def test_connected_agent_card_and_truncation(self):
        import json
        v = build_home_view({"name": "Support", "is_active": True,
                             "instruction": "x" * 300, "photo_url": None}, DASH)
        blob = json.dumps(v)
        assert "Connected agent" in blob and "Support" in blob
        section_texts = [b["text"]["text"] for b in v["blocks"] if b.get("type") == "section"]
        long_text = next(t for t in section_texts if t.startswith("x"))
        assert long_text.endswith("…") and len(long_text) <= 250


class TestAppSurfaceDispatch:
    """Webhook fan-out: the right event schedules the right background handler."""

    def _repo(self, active=True):
        account = MagicMock(); account.id = "acc1"; account.is_active = active
        repo = MagicMock(); repo.get_by_external_id.return_value = account
        return repo

    def test_messages_tab_open_schedules_welcome(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "app_home_opened", "user": "U1", "channel": "D1", "tab": "messages"},
            "T1", self._repo(), bg)
        args = bg.add_task.call_args[0]
        assert args[0] is slack_webhook.deliver_home_welcome
        assert args[1:] == ("acc1", "U1", "D1")

    def test_missing_tab_defaults_to_welcome(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "app_home_opened", "user": "U1", "channel": "D1"}, "T1", self._repo(), bg)
        assert bg.add_task.call_args[0][0] is slack_webhook.deliver_home_welcome

    def test_home_tab_open_schedules_home_publish(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "app_home_opened", "user": "U1", "tab": "home"}, "T1", self._repo(), bg)
        args = bg.add_task.call_args[0]
        assert args[0] is slack_webhook.publish_agent_home and args[1:] == ("acc1", "U1")

    def test_assistant_started_schedules_handler(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "assistant_thread_started",
             "assistant_thread": {"channel_id": "D2", "thread_ts": "111.222"}},
            "T1", self._repo(), bg)
        args = bg.add_task.call_args[0]
        assert args[0] is slack_webhook.handle_assistant_thread_started
        assert args[1:] == ("acc1", "D2", "111.222")

    def test_context_changed_is_noop(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "assistant_thread_context_changed"}, "T1", self._repo(), bg)
        bg.add_task.assert_not_called()

    def test_inactive_team_is_noop(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "app_home_opened", "user": "U1", "tab": "messages"},
            "T1", self._repo(active=False), bg)
        bg.add_task.assert_not_called()

    def test_missing_team_id_is_noop(self):
        bg = MagicMock()
        slack_webhook._dispatch_app_surface_event(
            {"type": "app_home_opened", "user": "U1"}, "", self._repo(), bg)
        bg.add_task.assert_not_called()


class TestHomeWelcomeDelivery:
    def _patch_common(self, monkeypatch):
        db = MagicMock(new=[], dirty=[], deleted=[])  # reads only, as the handlers do
        monkeypatch.setattr(slack_events, "session_off_loop", AsyncMock(return_value=db))
        account = MagicMock(); account.is_active = True
        repo = MagicMock(); repo.get_by_id.return_value = account
        monkeypatch.setattr(slack_events, "ChannelAccountRepository", lambda d: repo)
        monkeypatch.setattr(slack_events, "_assigned_agent", lambda d, a: None)
        monkeypatch.setattr(slack_events.SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        api = AsyncMock()
        monkeypatch.setattr(slack_events, "slack_api", api)
        return api

    @pytest.mark.asyncio
    async def test_welcome_sent_once(self, monkeypatch):
        api = self._patch_common(monkeypatch)
        redis = MagicMock()
        redis.set.side_effect = [True, None]  # first claims the slot, second is taken
        monkeypatch.setattr(slack_events, "get_redis", lambda: redis)

        await slack_events.deliver_home_welcome("acc1", "U1", "D1")
        await slack_events.deliver_home_welcome("acc1", "U1", "D1")

        assert api.await_count == 1
        assert api.await_args[0][0] == "chat.postMessage"
        assert api.await_args[0][2]["channel"] == "D1"

    @pytest.mark.asyncio
    async def test_no_channel_no_send(self, monkeypatch):
        api = self._patch_common(monkeypatch)
        monkeypatch.setattr(slack_events, "get_redis", lambda: None)
        await slack_events.deliver_home_welcome("acc1", "U1", "")
        api.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_session_is_let_go_before_any_slack_call(self, monkeypatch):
        """Slack can be slow or rate-limit; a connection slot requests share
        must not wait on it."""
        self._patch_common(monkeypatch)
        monkeypatch.setattr(slack_events, "get_redis", lambda: None)
        order = []
        monkeypatch.setattr(slack_events, "release_connection", lambda db: order.append("released"))

        async def slack(*args, **kwargs):
            order.append("slack")
        for name in ("slack_api", "set_assistant_status", "set_suggested_prompts", "publish_home_view"):
            monkeypatch.setattr(slack_events, name, slack)

        await slack_events.deliver_home_welcome("acc1", "U1", "D1")
        await slack_events.handle_assistant_thread_started("acc1", "D2", "111.222")
        await slack_events.publish_agent_home("acc1", "U1")

        assert order == ["released", "slack",
                         "released", "slack", "slack", "slack",
                         "released", "slack"]

    @pytest.mark.asyncio
    async def test_home_tab_signs_the_agent_photo_after_letting_the_session_go(self, monkeypatch):
        self._patch_common(monkeypatch)
        agent = MagicMock(display_name="Ava", is_active=True, instructions=["Help"])
        agent.customization.photo_url = "agents/ava.png"
        monkeypatch.setattr(slack_events, "_assigned_agent", lambda d, a: agent)
        monkeypatch.setattr(slack_events.settings, "S3_FILE_STORAGE", True)
        released = []
        monkeypatch.setattr(slack_events, "release_connection", lambda db: released.append(True))

        async def sign(url):
            assert released, "signed while still holding the session"
            return f"https://signed/{url}"
        monkeypatch.setattr(slack_events, "get_s3_signed_url", sign)
        build = MagicMock(return_value={})
        monkeypatch.setattr(slack_events, "build_home_view", build)
        monkeypatch.setattr(slack_events, "publish_home_view", AsyncMock())

        await slack_events.publish_agent_home("acc1", "U1")

        card = build.call_args.args[0]
        assert card["photo_url"] == "https://signed/agents/ava.png"
        assert card["name"] == "Ava"

    @pytest.mark.asyncio
    async def test_assistant_started_sets_status_prompts_and_welcome(self, monkeypatch):
        self._patch_common(monkeypatch)
        status = AsyncMock(); prompts = AsyncMock()
        monkeypatch.setattr(slack_events, "set_assistant_status", status)
        monkeypatch.setattr(slack_events, "set_suggested_prompts", prompts)
        api = AsyncMock()
        monkeypatch.setattr(slack_events, "slack_api", api)

        await slack_events.handle_assistant_thread_started("acc1", "D2", "111.222")

        status.assert_awaited_once()
        prompts.assert_awaited_once()
        api.assert_awaited_once()
        assert api.await_args[0][0] == "chat.postMessage"
        assert api.await_args[0][2].get("thread_ts") == "111.222"



class TestSlackEdit:
    @pytest.mark.asyncio
    async def test_edit_updates_the_message_in_its_channel(self, adapter, monkeypatch):
        from unittest.mock import AsyncMock, MagicMock
        api = AsyncMock(return_value={"ok": True, "ts": "1712.5"})
        monkeypatch.setattr("app.channels.slack.slack_api", api)
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        conversation = MagicMock(external_conversation_id="C1:1700.1")

        result = await adapter.edit_text(MagicMock(), conversation, "1712.5", "Fixed text")

        assert adapter.supports_edit is True
        assert result.ok
        api.assert_awaited_once_with("chat.update", "tok", {"channel": "C1", "ts": "1712.5", "text": "Fixed text"})

    @pytest.mark.asyncio
    async def test_an_edit_slack_refuses_says_why(self, adapter, monkeypatch):
        from unittest.mock import AsyncMock, MagicMock
        monkeypatch.setattr("app.channels.slack.slack_api", AsyncMock(return_value={"ok": False, "error": "cant_update_message"}))
        monkeypatch.setattr(adapter, "_access_token", lambda a: "tok")
        result = await adapter.edit_text(MagicMock(), MagicMock(external_conversation_id="C1"), "1712.5", "x")
        assert (result.ok, result.error) == (False, "cant_update_message")


THREAD_REPLY = make_event({
    "type": "message",
    "channel_type": "channel",
    "user": "U77",
    "text": "same problem here",
    "channel": "C9",
    "ts": "1720000050.000300",
    "thread_ts": "1720000000.000100",
})


class TestThreadFollowUps:
    """Replies in a channel thread without a mention: kept as follow-ups, for
    the webhook to drop unless the bot follows that thread."""

    @pytest.fixture(autouse=True)
    def no_cached_profiles(self):
        import app.channels.slack as slk
        slk._profiles.clear()
        yield
        slk._profiles.clear()

    def test_a_thread_reply_is_a_follow_up_in_the_threads_conversation(self, adapter):
        [m] = adapter.parse_inbound(THREAD_REPLY, bot_user_id="UBOT")
        assert m.thread_follow_up
        assert m.external_conversation_id == "C9:1720000000.000100"
        assert m.external_user_id == "U77" and m.text == "same problem here"
        assert not m.starts_thread

    def test_private_channels_too(self, adapter):
        ev = make_event({**THREAD_REPLY["event"], "channel_type": "group"})
        assert adapter.parse_inbound(ev, bot_user_id="UBOT")[0].thread_follow_up

    def test_top_level_channel_messages_are_none_of_its_business(self, adapter):
        top = {k: v for k, v in THREAD_REPLY["event"].items() if k != "thread_ts"}
        assert adapter.parse_inbound(make_event(top), bot_user_id="UBOT") == []
        assert not adapter.carries_message(make_event(top))

    def test_a_reply_that_mentions_the_bot_is_left_to_its_app_mention(self, adapter):
        ev = make_event({**THREAD_REPLY["event"], "text": "<@UBOT> any update?"})
        assert adapter.parse_inbound(ev, bot_user_id="UBOT") == []

    def test_without_the_bots_id_no_follow_up_is_kept(self, adapter):
        assert adapter.parse_inbound(THREAD_REPLY) == []
        assert adapter.carries_message(THREAD_REPLY)  # still worth the lookup

    def test_also_send_to_channel_is_still_a_reply(self, adapter):
        ev = make_event({**THREAD_REPLY["event"], "subtype": "thread_broadcast"})
        assert adapter.parse_inbound(ev, bot_user_id="UBOT")[0].thread_follow_up

    def test_edits_and_bot_messages_are_dropped_without_a_lookup(self, adapter):
        for extra in ({"subtype": "message_changed"}, {"bot_id": "B1"}):
            ev = make_event({**THREAD_REPLY["event"], **extra})
            assert adapter.parse_inbound(ev, bot_user_id="UBOT") == []
            assert not adapter.carries_message(ev)

    def test_mentions_and_dms_are_not_follow_ups(self, adapter):
        assert not adapter.parse_inbound(MENTION_EVENT, bot_user_id="UBOT")[0].thread_follow_up
        assert not adapter.parse_inbound(DM_EVENT, bot_user_id="UBOT")[0].thread_follow_up

    def test_only_the_bots_own_mention_is_removed(self, adapter):
        ev = make_event({**MENTION_EVENT["event"], "text": "<@UBOT> ask <@U77|grace> about it"})
        assert adapter.parse_inbound(ev, bot_user_id="UBOT")[0].text == "ask <@U77|grace> about it"
        # The bot unknown: every mention goes, as before
        assert adapter.parse_inbound(ev)[0].text == "ask  about it"

    @pytest.mark.asyncio
    async def test_mentioned_people_are_named(self, adapter, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock(side_effect=lambda method, token, payload, form=False: (
            {"ok": True, "user": {"real_name": "Grace Hopper"}} if payload["user"] == "U77"
            else {"ok": False, "error": "user_not_found"}))
        monkeypatch.setattr(slk, "slack_api", api)
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        inbound = adapter.parse_inbound(make_event(
            {**DM_EVENT["event"], "text": "ask <@U77> or <@U88>, then <@U77> again"}), bot_user_id="UBOT")[0]

        expanded = await adapter.expand_inbound(MagicMock(id="acc"), inbound)

        assert expanded.text == "ask @Grace Hopper or <@U88>, then @Grace Hopper again"
        assert api.await_count == 2  # each person looked up once

    @pytest.mark.asyncio
    async def test_a_found_profile_is_reused(self, adapter, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock(return_value={"ok": True, "user": {"real_name": "Grace Hopper"}})
        monkeypatch.setattr(slk, "slack_api", api)
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        account = MagicMock(id="acc")

        first = await adapter.fetch_profile(account, "U77")
        second = await adapter.fetch_profile(account, "U77")

        assert first == second == {"name": "Grace Hopper", "email": None}
        assert api.await_count == 1

    @pytest.mark.asyncio
    async def test_a_profile_not_found_is_asked_again(self, adapter, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock(return_value={"ok": False, "error": "ratelimited"})
        monkeypatch.setattr(slk, "slack_api", api)
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        account = MagicMock(id="acc")
        await adapter.fetch_profile(account, "U77")
        await adapter.fetch_profile(account, "U77")
        assert api.await_count == 2


class TestPermissions:
    def test_a_workspace_with_every_scope_is_current(self):
        from app.channels.slack import GRANTED_SCOPES_SETTING, OAUTH_SCOPES, permissions_outdated
        assert not permissions_outdated(MagicMock(settings={GRANTED_SCOPES_SETTING: OAUTH_SCOPES}))

    def test_one_installed_before_the_thread_scopes_is_outdated(self):
        from app.channels.slack import GRANTED_SCOPES_SETTING, permissions_outdated
        old = "app_mentions:read,chat:write,im:history,users:read"
        assert permissions_outdated(MagicMock(settings={GRANTED_SCOPES_SETTING: old}))

    def test_one_that_never_recorded_its_scopes_is_outdated(self):
        from app.channels.slack import permissions_outdated
        assert permissions_outdated(MagicMock(settings={}))
        assert permissions_outdated(MagicMock(settings=None))

    def test_the_bot_user_id_comes_from_the_stored_credentials(self):
        import json
        from app.channels.slack import bot_user_id
        from app.core.security import encrypt_api_key
        stored = encrypt_api_key(json.dumps({"access_token": "x", "bot_user_id": "UBOT"}))
        assert bot_user_id(MagicMock(encrypted_credentials=stored)) == "UBOT"
        assert bot_user_id(MagicMock(encrypted_credentials="not-a-token")) is None


class TestCatchUp:
    """The bot brought into a thread already under way reads what came before."""

    MENTION_IN_THREAD = make_event({**MENTION_EVENT["event"], "ts": "1720000050.000100",
                                    "thread_ts": "1720000000.000100"})

    @pytest.fixture
    def slack(self, monkeypatch):
        import app.channels.slack as slk
        api = AsyncMock(return_value={"ok": True, "messages": [
            {"user": "U42", "ts": "1720000000.000100", "text": "VPN down for anyone else?"},
            {"bot_id": "B1", "user": "UOTHERBOT", "ts": "1720000010.000100", "text": "Ticket bot here"},
            {"user": "U77", "ts": "1720000020.000100", "subtype": "channel_join", "text": "joined"},
            {"user": "U77", "ts": "1720000030.000100", "text": "same, since 9am"},
            {"user": "U78", "ts": "1720000040.000100", "subtype": "thread_broadcast", "text": "me too"},
            {"user": "U42", "ts": "1720000050.000100", "text": "<@UBOT> can you help?"},
        ]})
        monkeypatch.setattr(slk, "slack_api", api)
        monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
        monkeypatch.setattr(slk, "bot_user_id", lambda account: "UBOT")
        return api

    def test_a_mention_inside_a_thread_marks_where_to_read_up_to(self, adapter):
        [m] = adapter.parse_inbound(self.MENTION_IN_THREAD, bot_user_id="UBOT")
        assert m.catch_up_before == "1720000050.000100"

    def test_a_mention_that_starts_a_thread_has_nothing_to_read(self, adapter):
        assert adapter.parse_inbound(MENTION_EVENT, bot_user_id="UBOT")[0].catch_up_before is None

    def test_a_reply_in_a_thread_marks_where_to_read_up_to(self, adapter):
        # Read only if it opens a new chat: the requester reopening a closed one
        [m] = adapter.parse_inbound(THREAD_REPLY, bot_user_id="UBOT")
        assert m.catch_up_before == "1720000050.000300"

    @pytest.mark.asyncio
    async def test_people_s_earlier_messages_are_read_in_one_call(self, adapter, slack):
        [m] = adapter.parse_inbound(self.MENTION_IN_THREAD, bot_user_id="UBOT")

        earlier = await adapter.catch_up(MagicMock(id="acc"), m)

        assert [(e.external_user_id, e.text) for e in earlier] == [
            ("U42", "VPN down for anyone else?"), ("U77", "same, since 9am"), ("U78", "me too")]
        assert all(e.thread_history and e.external_conversation_id == m.external_conversation_id for e in earlier)
        assert earlier[0].timestamp.timestamp() == pytest.approx(1720000000.0001)
        slack.assert_awaited_once()
        method, _, payload = slack.await_args.args
        assert method == "conversations.replies"
        assert payload == {"channel": "C9", "ts": "1720000000.000100", "latest": "1720000050.000100",
                           "inclusive": "false", "limit": 15}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("answer", [{"ok": False, "error": "missing_scope"},
                                        {"ok": False, "error": "ratelimited"},
                                        RuntimeError("timeout")])
    async def test_a_refusal_reads_nothing(self, adapter, slack, answer):
        slack.side_effect = answer if isinstance(answer, Exception) else None
        slack.return_value = None if isinstance(answer, Exception) else answer
        [m] = adapter.parse_inbound(self.MENTION_IN_THREAD, bot_user_id="UBOT")
        assert await adapter.catch_up(MagicMock(id="acc"), m) == []

    @pytest.mark.asyncio
    async def test_nothing_is_read_for_a_message_that_needs_none(self, adapter, slack):
        [m] = adapter.parse_inbound(MENTION_EVENT, bot_user_id="UBOT")
        assert await adapter.catch_up(MagicMock(id="acc"), m) == []
        slack.assert_not_awaited()
