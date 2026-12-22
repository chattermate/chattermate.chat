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


The reply-model hook (app.services.reply_model) and where chat calls it: each
widget message and channel message asks which AI setup it runs on, the widget
socket's stored setup is never replaced, a failed reply is reported, and
without an extension (or if it errors) nothing changes.
"""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.agents.chat_agent import ChatAgent
from app.api import widget_chat
from app.core.security import encrypt_api_key
from app.models.ai_config import AIModelType
from app.services import channel_chat, reply_model
from app.services.channel_chat import process_channel_message
from app.services.message_delivery import DeliveryResult
from tests.api.test_widget_ai_off import chat, plan_says, sio  # noqa: F401 - fixtures
from tests.services.test_channel_chat import (  # noqa: F401 - fixtures
    account, make_inbound, mock_sio, routed_account, use_test_db,
)

OWN_KEY = "sk-own-fallback"


def own_key_setup(primary):
    return SimpleNamespace(model_type=AIModelType.OPENAI, model_name="gpt-4.1-mini",
                           encrypted_api_key=encrypt_api_key(OWN_KEY), settings={}, primary=primary)


@pytest.fixture
def picks_own_key(monkeypatch):
    """An extension that sends every reply to the org's own key."""
    chosen = MagicMock(side_effect=lambda db, org_id, config: own_key_setup(getattr(config, "primary", config)))
    monkeypatch.setattr(reply_model, "_reply_config", chosen)
    return chosen


class TestHook:
    def test_without_an_extension_the_orgs_setup_is_used(self, monkeypatch):
        monkeypatch.setattr(reply_model, "_reply_config", None)
        config = SimpleNamespace(model_type="CHATTERMATE")
        assert reply_model.reply_ai_config(MagicMock(), uuid4(), config) is config

    def test_no_setup_stays_none(self, picks_own_key):
        assert reply_model.reply_ai_config(MagicMock(), uuid4(), None) is None
        picks_own_key.assert_not_called()

    def test_an_extension_error_falls_back_to_the_orgs_own(self, monkeypatch):
        monkeypatch.setattr(reply_model, "_reply_config", MagicMock(side_effect=RuntimeError("down")))
        primary = SimpleNamespace(model_type="CHATTERMATE")
        db = MagicMock()
        assert reply_model.reply_ai_config(db, uuid4(), own_key_setup(primary)) is primary
        db.rollback.assert_called_once()

    def test_the_socket_session_is_copied(self, picks_own_key):
        primary = SimpleNamespace(model_type="CHATTERMATE")
        stored = {"ai_config": primary, "org_id": "o"}
        reply = reply_model.session_for_reply(MagicMock(), "o", stored)
        assert stored["ai_config"] is primary and reply["ai_config"].model_type == AIModelType.OPENAI

    def test_a_failure_is_reported_and_never_raises(self, monkeypatch):
        reported = MagicMock(side_effect=RuntimeError("down"))
        monkeypatch.setattr(reply_model, "_note_failure", reported)
        error = ValueError("401")
        reply_model.note_reply_failure("org", "OPENAI", error)
        reported.assert_called_once_with("org", "OPENAI", error)
        reply_model.note_reply_failure(None, "OPENAI", error)
        assert reported.call_count == 1

    @pytest.mark.asyncio
    async def test_on_the_event_loop_the_report_runs_on_a_thread(self, monkeypatch):
        loop_thread = threading.get_ident()
        done = threading.Event()
        ran_on = []

        def reported(*_args):
            ran_on.append(threading.get_ident())
            done.set()

        monkeypatch.setattr(reply_model, "_note_failure", reported)
        reply_model.note_reply_failure("org", "OPENAI", ValueError("401"))
        assert await asyncio.to_thread(done.wait, 5)
        assert ran_on and ran_on[0] != loop_thread


def test_a_failed_turn_is_reported_with_its_model(monkeypatch):
    agent = ChatAgent.__new__(ChatAgent)
    agent.org_id, agent.model_type = "org-1", "OPENAI"
    reported = MagicMock()
    monkeypatch.setattr("app.agents.chat_agent.note_reply_failure", reported)
    monkeypatch.setattr("app.agents.chat_agent.SessionLocal", MagicMock())
    error = RuntimeError("401 invalid key")
    agent._error_turn(error, "s", None, "a", "c")
    reported.assert_called_once_with("org-1", "OPENAI", error)


@pytest.mark.asyncio
class TestWidget:
    async def test_each_message_runs_on_the_reply_setup(self, chat, sio, picks_own_key, monkeypatch):
        plan_says(monkeypatch, True)
        stored = sio.get_session.return_value
        primary = stored["ai_config"]
        with patch("app.services.widget_reply.ChatAgent.create_async", AsyncMock()) as create_async:
            await widget_chat.handle_widget_chat("sid", {"message": "one"})
            await widget_chat.handle_widget_chat("sid", {"message": "two"})
        assert picks_own_key.call_count == 2
        kwargs = create_async.await_args.kwargs
        assert kwargs["model_type"] == AIModelType.OPENAI and kwargs["api_key"] == OWN_KEY
        # The next message decides again from the org's own setup
        assert stored["ai_config"] is primary
        assert picks_own_key.call_args.args[2] is primary

    async def test_the_plan_is_asked_about_the_reply_setup(self, chat, sio, picks_own_key, monkeypatch):
        asked = MagicMock(return_value=False)
        monkeypatch.setattr(widget_chat, "plan_allows_ai", asked)
        await widget_chat.handle_widget_chat("sid", {"message": "hi"})
        assert asked.call_args.args[2] == AIModelType.OPENAI


@pytest.mark.asyncio
async def test_a_channel_reply_runs_on_the_reply_setup(db, routed_account, use_test_db, test_ai_config,
                                                       mock_sio, picks_own_key):
    response = SimpleNamespace(message="hi there", transfer_to_human=False, end_chat=False,
                               request_lead_capture=False)
    fake_agent = MagicMock(get_response=AsyncMock(return_value=response), safe_cleanup_mcp_tools=AsyncMock())
    with patch.object(channel_chat.ChatAgent, "create_async", AsyncMock(return_value=fake_agent)) as create_async, \
         patch.object(channel_chat, "deliver_to_customer", AsyncMock(return_value=DeliveryResult(ok=True))):
        await process_channel_message(routed_account.id, make_inbound())
    picks_own_key.assert_called_once()
    kwargs = create_async.await_args.kwargs
    assert kwargs["model_type"] == "OPENAI" and kwargs["api_key"] == OWN_KEY
