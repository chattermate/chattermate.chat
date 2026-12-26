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

import pytest

from app.agents import chat_agent
from app.agents.chat_agent import ChatAgent
from app.models.schemas.chat import ChatResponse
from app.services import reply_ui
from app.services.reply_ui import TurnEvents
from tests.agents.test_chat_agent_tools_with_transfer import build_agent, finished_turn, model_reply, prompt_of

ITEM = {"type": "image", "url": "https://x.com/a.png", "label": "The valve"}


class _Picker:
    instructions = "SHOW MEDIA RULES"

    def offer(self, media):
        return ""

    def take(self, message):
        return message.replace("[[pick]]", "").strip(), [ITEM] if "[[pick]]" in message else []

    def reset(self):
        pass


class _Layer:
    payload_keys = frozenset({reply_ui.MEDIA_KEY})
    picker = _Picker()

    def reply_extras(self, events):
        return {}

    def media_picker(self, db, organization_id, agent_id):
        return self.picker


@pytest.fixture(autouse=True)
def layer():
    layer = _Layer()
    reply_ui.install(layer)
    yield layer
    reply_ui.install(None)


def _finish(agent: ChatAgent, message: str):
    stored = []
    agent._store_bot_message = lambda repo, data: stored.append(data)
    return finished_turn(agent, model_reply(message=message)), stored[0]


@pytest.mark.parametrize("channel, events", [(None, TurnEvents()), ("telegram", None)])
def test_a_pick_leaves_the_text_and_is_stored_with_the_reply(channel, events):
    agent = build_agent(transfer=False, channel=channel, turn_events=events)
    assert "SHOW MEDIA RULES" in prompt_of(agent)
    reply, stored = _finish(agent, "Turn the valve. [[pick]]")
    assert reply.message == stored["message"] == "Turn the valve."
    assert stored["attributes"]["media"] == [ITEM] == agent.last_ui_extras["media"]


def test_an_answer_without_a_pick_stores_none():
    _, stored = _finish(build_agent(transfer=False, turn_events=TurnEvents()), "Turn the valve.")
    assert "media" not in stored["attributes"]


def test_a_reply_the_guardrail_replaced_shows_none(monkeypatch):
    monkeypatch.setattr(chat_agent, "check_output", lambda message, **_: ("I can't help with that.", True))
    _, stored = _finish(build_agent(transfer=False, turn_events=TurnEvents()), "Our rules say… [[pick]]")
    assert stored["message"] == "I can't help with that."
    assert "media" not in stored["attributes"]


def test_a_handover_line_does_not_show_the_answers():
    agent, stored = build_agent(transfer=True, turn_events=TurnEvents()), []
    agent._store_bot_message = lambda repo, data: stored.append(data)
    agent._turn_media = [ITEM]
    agent.store_handover_reply(
        ChatResponse(message="Connecting you to a teammate", transfer_to_human=True), "s", "o", "a", "c", None)
    assert "media" not in stored[0]["attributes"] and "media" not in agent.last_ui_extras


def test_a_chat_that_cannot_draw_them_is_not_told_about_them():
    """The dashboard's onboarding test chat: a widget without the panel."""
    agent = build_agent(transfer=False, channel="web", turn_events=None)
    assert agent.page_media is None and "SHOW MEDIA RULES" not in prompt_of(agent)


def test_an_agent_with_it_off_keeps_its_prompt(layer):
    layer.picker = None
    agent = build_agent(transfer=False, turn_events=TurnEvents())
    assert agent.page_media is None and "SHOW MEDIA RULES" not in prompt_of(agent)


def test_a_failing_layer_leaves_the_answer_as_text(layer, monkeypatch):
    def broken(*_):
        raise ValueError("boom")
    monkeypatch.setattr(_Layer, "media_picker", broken)
    reply, _ = _finish(build_agent(transfer=False, turn_events=TurnEvents()), "Turn the valve.")
    assert reply.message == "Turn the valve."


def test_a_failing_pick_keeps_the_text(monkeypatch):
    agent = build_agent(transfer=False, turn_events=TurnEvents())
    monkeypatch.setattr(_Picker, "take", lambda self, message: None)
    assert _finish(agent, "Turn the valve.")[0].message == "Turn the valve."
