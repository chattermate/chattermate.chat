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

A model on the json-tool path that answers in plain text ("I'll connect you
with the team") used to lose the handover: only the text was kept. The agent
now asks once more for the `json` tool and keeps the turn's actions.
"""

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from app.agents import json_tool_repair
from app.agents.chat_agent import _GROQ_JSON_TOOL_SCHEMA, _build_chat_response_from_capture
from app.agents.json_tool_repair import (
    ask_for_json_tool,
    is_field_residue,
    last_visitor_message,
    repair_instructions,
    repair_schema,
)
from app.models.schemas.chat import ChatResponse, TransferReasonType
from tests.agents.test_chat_agent_tools_with_transfer import build_agent

VISITOR = "Can I speak to a real person please?"
DRAFT = "Of course! I'll connect you with one of our team members right away."


def msg(role, content):
    return SimpleNamespace(role=role, content=content)


def plain_text_run(visitor=VISITOR, draft=DRAFT):
    """An agno run that ended with text and no `json` tool call."""
    return SimpleNamespace(content="", messages=[
        msg("system", "You are a helpful assistant"),
        msg("user", visitor),
        msg("assistant", draft),
    ])


class _FakeAgent:
    """Stands in for agno's Agent: "the model" calls the json tool with `args`,
    or answers `text`, or raises."""
    args = None
    text = ""
    error = None
    seen = []

    def __init__(self, model, tools, instructions, **kwargs):
        self.model = model
        self.tool = tools[0]
        self.instructions = instructions
        _FakeAgent.seen.append(self)

    async def arun(self, prompt):
        self.prompt = prompt
        if _FakeAgent.error:
            raise _FakeAgent.error
        if _FakeAgent.args is not None:
            self.tool.entrypoint(**_FakeAgent.args)
        return SimpleNamespace(content=_FakeAgent.text)


@pytest.fixture
def fake_agent():
    _FakeAgent.args, _FakeAgent.text, _FakeAgent.error, _FakeAgent.seen = None, "", None, []
    with patch("agno.agent.Agent", _FakeAgent):
        yield _FakeAgent


def a_model(**attrs):
    return lambda: Mock(**{"reasoning_effort": None, **attrs})


def reask(can_transfer=True, can_end_chat=True, make_model=a_model()):
    return asyncio.run(ask_for_json_tool(
        make_model, _GROQ_JSON_TOOL_SCHEMA, VISITOR, DRAFT,
        can_transfer=can_transfer, can_end_chat=can_end_chat, timeout=5))


class TestReask:
    def test_returns_the_action_fields_but_not_the_message(self, fake_agent):
        fake_agent.args = {"message": "something else", "transfer_to_human": True,
                           "transfer_reason": "DIRECT_REQUEST"}
        assert reask() == {"transfer_to_human": True, "transfer_reason": "DIRECT_REQUEST"}

    def test_the_prompt_carries_the_visitor_message_and_the_reply(self, fake_agent):
        fake_agent.args = {"message": DRAFT}
        reask()
        prompt = fake_agent.seen[0].prompt
        assert VISITOR in prompt and DRAFT in prompt

    def test_the_tool_is_not_named_json_and_runs_cold(self, fake_agent):
        """In the re-ask, Ollama often returned an empty turn for a call to `json`."""
        fake_agent.args = {"message": DRAFT}
        reask()
        assert fake_agent.seen[0].tool.name == json_tool_repair.TOOL_NAME != "json"
        assert json_tool_repair.TOOL_NAME in fake_agent.seen[0].instructions
        assert fake_agent.seen[0].model.temperature == 0

    def test_a_reasoning_model_keeps_its_temperature(self, fake_agent):
        """OpenAI reasoning models reject temperature."""
        fake_agent.args = {"message": DRAFT}
        reask(make_model=a_model(reasoning_effort="none", temperature=None))
        assert fake_agent.seen[0].model.temperature is None

    def test_arguments_written_as_text_still_count(self, fake_agent):
        fake_agent.text = '{"message": "x", "transfer_to_human": true}'
        assert reask() == {"transfer_to_human": True}

    def test_plain_text_again_gives_nothing(self, fake_agent):
        fake_agent.text = DRAFT
        assert reask() is None

    def test_a_failing_model_gives_nothing(self, fake_agent):
        fake_agent.error = RuntimeError("400 from the server")
        assert reask() is None

    def test_a_slow_model_gives_nothing(self, fake_agent):
        async def hang(self, prompt):
            await asyncio.sleep(10)
        with patch.object(_FakeAgent, "arun", hang):
            assert asyncio.run(ask_for_json_tool(
                a_model(), _GROQ_JSON_TOOL_SCHEMA, VISITOR, DRAFT,
                can_transfer=True, can_end_chat=True, timeout=0.05)) is None

    def test_no_transfer_without_a_person_to_reach(self, fake_agent):
        fake_agent.args = {"message": DRAFT, "transfer_to_human": True, "end_chat": False}
        assert reask(can_transfer=False) == {"end_chat": False}
        assert "transfer" not in fake_agent.seen[0].instructions

    def test_a_reason_without_its_flag_counts_as_the_flag(self, fake_agent):
        """Seen live: qwen2.5 set transfer_reason and transfer_description and
        left transfer_to_human out, so the handover never happened."""
        fake_agent.args = {"message": DRAFT, "transfer_reason": "DIRECT_REQUEST",
                           "transfer_description": "Wants a person"}
        assert reask()["transfer_to_human"] is True

    def test_an_explicit_false_flag_is_kept(self, fake_agent):
        fake_agent.args = {"message": DRAFT, "transfer_to_human": False, "transfer_reason": "DIRECT_REQUEST"}
        assert reask()["transfer_to_human"] is False

    def test_no_end_chat_while_a_lead_capture_is_pending(self, fake_agent):
        fake_agent.args = {"message": DRAFT, "end_chat": True}
        assert reask(can_end_chat=False) == {}
        assert "end_chat" not in fake_agent.seen[0].instructions


class TestFieldResidue:
    @pytest.mark.parametrize("text", ["transfer_to_human:", '{"message":', "end_chat: true", "  message  "])
    def test_field_names_and_json_scraps_are_residue(self, text):
        assert is_field_residue(text, _GROQ_JSON_TOOL_SCHEMA)

    @pytest.mark.parametrize("text", ["We close at 13:00.", "Yes", "", None, "4", "message me later"])
    def test_real_replies_are_not(self, text):
        assert not is_field_residue(text, _GROQ_JSON_TOOL_SCHEMA)


class TestSchemaAndPrompt:
    def test_the_schema_keeps_only_message_and_the_allowed_actions(self):
        schema = repair_schema(_GROQ_JSON_TOOL_SCHEMA, can_transfer=True, can_end_chat=True)
        assert set(schema["properties"]) == {
            "message", "transfer_to_human", "transfer_reason", "transfer_description",
            "end_chat", "end_chat_reason", "end_chat_description"}
        # Reasons keep their enum, so the model picks a valid one
        assert schema["properties"]["transfer_reason"]["enum"]

    def test_lead_capture_stays_with_the_main_run(self):
        schema = repair_schema(_GROQ_JSON_TOOL_SCHEMA, can_transfer=True, can_end_chat=True)
        assert "request_lead_capture" not in schema["properties"]
        assert "lead" not in repair_instructions(True, True)

    def test_last_visitor_message_is_the_newest_user_turn(self):
        run = SimpleNamespace(messages=[msg("user", "first"), msg("assistant", "a"),
                                        msg("user", "second"), msg("assistant", "b")])
        assert last_visitor_message(run) == "second"
        assert last_visitor_message(SimpleNamespace(messages=[])) is None


def json_tool_agent(**kwargs):
    agent = build_agent(**kwargs)
    agent._use_json_tool_output = True
    agent._json_tool_capture = {}
    agent.knowledge_tool = None
    return agent


def finish(agent, run):
    chat_repo = Mock()
    chat_repo.create_message.return_value = SimpleNamespace(id=1)
    return asyncio.run(agent._finish_turn(
        run, None, "session-1", agent.org_id, agent.agent_id, agent.customer_id, Mock(), chat_repo))


class TestHandoverSurvivesAPlainTextReply:
    def test_a_plain_text_handover_reaches_the_team(self):
        agent = json_tool_agent()
        handed_over = ChatResponse(message="Connecting you now.", transfer_to_human=True)
        agent._handle_transfer = AsyncMock(return_value=handed_over)
        fields = {"transfer_to_human": True, "transfer_reason": "DIRECT_REQUEST"}
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=fields)) as ask:
            reply = finish(agent, plain_text_run())
        assert ask.await_args.kwargs["can_transfer"] is True
        agent._handle_transfer.assert_awaited_once()
        sent = agent._handle_transfer.await_args.kwargs["response_content"]
        assert sent.message == DRAFT
        assert sent.transfer_reason == TransferReasonType.DIRECT_REQUEST
        assert reply is handed_over

    def test_the_reply_text_is_kept_when_the_reask_fails(self):
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock()
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=None)):
            reply = finish(agent, plain_text_run(visitor="what time is checkout?", draft="Checkout is at 11 am."))
        agent._handle_transfer.assert_not_awaited()
        assert reply.message == "Checkout is at 11 am."

    def test_an_agent_without_handover_says_so_to_the_reask(self):
        agent = json_tool_agent(transfer=False)
        agent._handle_transfer = AsyncMock()
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value={})) as ask:
            finish(agent, plain_text_run())
        assert ask.await_args.kwargs["can_transfer"] is False
        agent._handle_transfer.assert_not_awaited()

    def test_json_written_as_text_needs_no_reask(self):
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock(return_value=ChatResponse(message="ok"))
        draft = '{"message": "Connecting you.", "transfer_to_human": true, "transfer_reason": "DIRECT_REQUEST"}'
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock()) as ask:
            finish(agent, plain_text_run(draft=draft))
        ask.assert_not_awaited()
        agent._handle_transfer.assert_awaited_once()

    def test_json_inside_the_text_needs_no_reask(self):
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock(return_value=ChatResponse(message="ok"))
        draft = 'Sure thing! {"transfer_to_human": true, "message": "Connecting you."}'
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock()) as ask:
            finish(agent, plain_text_run(draft=draft))
        ask.assert_not_awaited()
        agent._handle_transfer.assert_awaited_once()

    def test_a_reply_that_is_only_a_number_still_gets_the_reask(self):
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock(return_value=ChatResponse(message="ok"))
        fields = {"transfer_to_human": True, "transfer_reason": "DIRECT_REQUEST"}
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=fields)) as ask:
            finish(agent, plain_text_run(visitor="how many? and let me talk to someone", draft="4"))
        ask.assert_awaited_once()
        agent._handle_transfer.assert_awaited_once()

    def test_the_reask_never_outlasts_its_own_cap(self):
        agent = json_tool_agent()
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=None)) as ask, \
             patch("app.agents.chat_agent.settings.AGENT_RUN_TIMEOUT", 600):
            finish(agent, plain_text_run(visitor="hi", draft="Hello!"))
        assert ask.await_args.kwargs["timeout"] == 120

    def test_a_field_name_reply_is_never_shown_and_still_hands_over(self):
        agent = json_tool_agent()
        handed_over = ChatResponse(message="Connecting you now.", transfer_to_human=True)
        agent._handle_transfer = AsyncMock(return_value=handed_over)
        fields = {"transfer_to_human": True, "transfer_reason": "DIRECT_REQUEST"}
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=fields)):
            reply = finish(agent, plain_text_run(draft="transfer_to_human:"))
        sent = agent._handle_transfer.await_args.kwargs["response_content"]
        assert "transfer_to_human" not in sent.message
        assert reply is handed_over

    def test_a_field_name_reply_without_actions_gets_the_fallback_line(self):
        from app.agents.chat_agent import _EMPTY_TURN_FALLBACK
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock()
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=None)), \
             patch("app.agents.chat_agent.ask_for_reply", AsyncMock(return_value=None)) as ask_again:
            reply = finish(agent, plain_text_run(draft="transfer_to_human:"))
        ask_again.assert_awaited_once()
        assert reply.message == _EMPTY_TURN_FALLBACK

    def test_a_field_name_reply_is_written_again_by_the_model(self):
        agent = json_tool_agent()
        agent._handle_transfer = AsyncMock()
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=None)), \
             patch("app.agents.chat_agent.ask_for_reply", AsyncMock(return_value="Gern, wie kann ich helfen?")):
            reply = finish(agent, plain_text_run(draft="transfer_to_human:"))
        assert reply.message == "Gern, wie kann ich helfen?"

    def test_the_reask_gets_only_what_is_left_of_the_turn(self):
        agent = json_tool_agent()
        agent._turn_started = time.monotonic() - 550
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock(return_value=None)) as ask, \
             patch("app.agents.chat_agent.settings.AGENT_RUN_TIMEOUT", 600):
            finish(agent, plain_text_run(visitor="hi", draft="Hello!"))
        assert 45 <= ask.await_args.kwargs["timeout"] <= 50

    def test_no_reask_when_the_turn_has_run_out_of_time(self):
        agent = json_tool_agent()
        agent._turn_started = time.monotonic() - 595
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock()) as ask, \
             patch("app.agents.chat_agent.settings.AGENT_RUN_TIMEOUT", 600):
            reply = finish(agent, plain_text_run(visitor="hi", draft="Hello!"))
        ask.assert_not_awaited()
        assert reply.message == "Hello!"

    def test_no_reask_when_there_is_nothing_it_could_record(self):
        """No handover on this agent and a lead capture pending: neither a
        transfer nor end_chat may be set, so the extra call would be wasted."""
        agent = json_tool_agent(transfer=False)
        agent.lead_capture_enabled, agent.lead_already_captured = True, False
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock()) as ask:
            finish(agent, plain_text_run())
        ask.assert_not_awaited()

    def test_a_json_tool_call_needs_no_reask(self):
        agent = json_tool_agent()
        agent._json_tool_capture.update({"message": "Checkout is at 11 am."})
        with patch("app.agents.chat_agent.ask_for_json_tool", AsyncMock()) as ask:
            reply = finish(agent, plain_text_run())
        ask.assert_not_awaited()
        assert reply.message == "Checkout is at 11 am."


def test_one_bad_value_does_not_cost_the_transfer():
    """A reason outside the enum used to throw away every field but the message."""
    reply = _build_chat_response_from_capture({
        "message": "Connecting you.", "transfer_to_human": True,
        "transfer_reason": "Visitor requested to speak to a person"})
    assert reply.transfer_to_human is True
    assert reply.transfer_reason is None
    assert reply.message == "Connecting you."
