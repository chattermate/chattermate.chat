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

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.agents.chat_agent import ChatAgent
from app.core.config import settings
from app.models.schemas.chat import ChatResponse

LEAD_FIELDS = [
    {"key": "email", "standard": True, "enabled": True, "required": True},
    {"key": "name", "standard": True, "enabled": True, "required": True},
    {"key": "company", "standard": True, "enabled": True, "required": False},
]


def build_agent(known_email: str = None, known_name: str = None, trusted: bool = True) -> ChatAgent:
    """A ChatAgent with everything external stubbed, to read the prompt it built.

    `known_email`/`known_name` stand for a visitor we already hold details for:
    one who passed the email gate, or who an embedding app identified.
    `trusted` is whether this conversation may be told them (widget_identity).
    """
    agent_data = Mock()
    agent_data.name = "Sales"
    agent_data.jira_enabled = False
    agent_data.transfer_to_human = False
    agent_data.ask_for_rating = False
    agent_data.ticketing_enabled = False
    agent_data.instructions = ["You are a helpful assistant"]

    lead_config = Mock()
    lead_config.enabled = True
    lead_config.fields = LEAD_FIELDS
    lead_config.require_consent = True
    lead_config.guidance = None

    customer = Mock()
    customer.email = known_email
    customer.full_name = known_name
    customer.external_id = None

    storage = Mock()
    storage.get_session_state.return_value = {"status": "active"}

    customer_repo = MagicMock()
    customer_repo.return_value.get_by_id.return_value = customer
    # The real staticmethod decides what counts as a stand-in address.
    customer_repo.is_placeholder_email = staticmethod(
        lambda email: (not email) or ('@noemail.com' in email) or email.endswith('.channel')
    )

    lead_repo = MagicMock()
    lead_repo.return_value.get_by_agent.return_value = lead_config

    with patch('app.agents.chat_agent.get_db') as mock_get_db, \
         patch('app.agents.chat_agent.JiraRepository') as mock_jira_repo, \
         patch('app.repositories.customer.CustomerRepository', customer_repo), \
         patch('app.repositories.lead_capture.LeadCaptureConfigRepository', lead_repo), \
         patch('app.services.lead_capture.has_captured_lead', return_value=False), \
         patch('app.agents.chat_agent.trusts_identity_in_session', return_value=trusted), \
         patch('app.tools.knowledge_search_byagent.KnowledgeSearchByAgent', return_value=Mock()), \
         patch('app.agents.chat_agent.EncryptedPostgresAgentStorage', return_value=storage), \
         patch('app.agents.chat_agent.settings.DATABASE_URL', "mock://test"), \
         patch.dict('os.environ', {}, clear=True):
        mock_get_db.return_value = iter([MagicMock(spec=Session)])
        mock_jira_repo.return_value.get_agent_with_jira_config.return_value = agent_data

        return ChatAgent(
            api_key="test-key",
            model_name="gpt-4",
            model_type="openai",
            org_id=str(uuid4()),
            agent_id=str(uuid4()),
            customer_id=str(uuid4()),
            session_id=str(uuid4()),
        )


def prompt_of(agent: ChatAgent) -> str:
    """The built prompt on one line: the blocks are indented heredocs, so a
    sentence is only contiguous once the wrapping whitespace is collapsed."""
    instructions = agent.agent.instructions
    text = "\n".join(instructions) if isinstance(instructions, list) else instructions
    return " ".join((text or "").split())


class TestLeadCapturePrompt:
    """A visitor who passed the email gate, or who an embedding app identified,
    was still asked to type their address again — and then told "Email: Not
    provided". The details we already hold have to reach the lead-capture block
    the same way they reach the ticket block."""

    def test_a_known_email_is_handed_over_not_asked_for(self):
        agent = build_agent(known_email="ravi@academy.example", known_name="Ravi Kumar")
        prompt = prompt_of(agent)

        assert "ALREADY KNOWN" in prompt
        assert 'their email is "ravi@academy.example" - put exactly that in lead_email' in prompt
        assert 'their name is "Ravi Kumar" - put exactly that in lead_name' in prompt
        assert "Do NOT ask for these" in prompt
        # It must still count toward recording, or the agent stalls waiting for
        # a detail it was told not to ask for.
        assert "count them as collected" in prompt
        # And the visitor can still correct us.
        assert "volunteers a different value" in prompt

    def test_details_are_not_recited_to_a_visitor_who_only_claimed_the_customer(self):
        """Someone who typed another person's email into the widget is bound to
        that customer, but must not hear their name or address from the bot."""
        prompt = prompt_of(build_agent(known_email="ravi@academy.example", known_name="Ravi Kumar",
                                       trusted=False))

        assert "ALREADY KNOWN" not in prompt
        assert "Ravi Kumar" not in prompt
        assert "ravi@academy.example" not in prompt

    def test_an_unknown_visitor_is_still_asked(self):
        prompt = prompt_of(build_agent())

        assert "ALREADY KNOWN" not in prompt
        # The ordinary collection instructions are untouched.
        assert "LEAD CAPTURE (IMPORTANT)" in prompt
        assert "REQUIRED: email, name" in prompt

    def test_a_placeholder_address_does_not_count_as_known(self):
        """Anonymous widget visitors carry a …@noemail.com stand-in. Handing that
        to the agent as the lead's email would record an address nobody can reach."""
        prompt = prompt_of(build_agent(known_email="1738000000000@noemail.com"))

        assert "ALREADY KNOWN" not in prompt
        assert "noemail.com" not in prompt


class TestLeadCaptureOnThePlan:
    def test_a_plan_without_it_leaves_the_prompt_alone(self):
        with patch('app.agents.chat_agent.plan_feature_on', return_value=False):
            agent = build_agent()

        assert agent.lead_capture_enabled is False

    def test_a_plan_with_it_turns_it_on(self):
        with patch('app.agents.chat_agent.plan_feature_on', return_value=True):
            agent = build_agent()

        assert agent.lead_capture_enabled is True


@pytest.fixture
def ask_after_answer(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_LEAD_ASK_AFTER_ANSWER", True)


@pytest.fixture
def ask_legacy(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_LEAD_ASK_AFTER_ANSWER", False)


class TestAskAfterAnswerPrompt:
    """A Dust & Fry bot answered "how much is french fries with ranch dust" with
    "I couldn't find the price… What's your name?". The old prompt said a great
    time to ask is "right after you have answered", and the model counted the
    miss as an answer."""

    def test_a_reply_that_could_not_answer_must_not_ask(self, ask_after_answer):
        prompt = prompt_of(build_agent())

        assert "only in a reply that actually answered" in prompt
        assert "NEVER ask in a reply where you say you don't know, couldn't find it" in prompt
        assert "set could_not_answer=true" in prompt
        assert "Never ask on the very first message" in prompt

    def test_the_ask_goes_in_its_own_field(self, ask_after_answer):
        prompt = prompt_of(build_agent())

        assert "in lead_question, NOT in message" in prompt

    def test_the_old_timing_is_gone(self, ask_after_answer):
        prompt = prompt_of(build_agent())

        assert "a great time is right after" not in prompt
        assert "optional details EARLY" not in prompt

    def test_the_existing_rules_stay(self, ask_after_answer):
        prompt = prompt_of(build_agent())

        assert "Ask for each optional field AT MOST ONCE." in prompt
        assert "EMAIL VALIDATION" in prompt
        assert "RECORD NOW" in prompt

    def test_switched_off_the_prompt_is_as_it_was(self, ask_legacy):
        prompt = prompt_of(build_agent())

        assert "a great time is right after you have answered" in prompt
        assert "optional details EARLY" in prompt
        assert "lead_question" not in prompt

    def test_a_captured_lead_takes_no_more_asks(self):
        agent = build_agent()
        assert agent._lead_pending() is True

        agent.lead_already_captured = True
        reply = finished_turn(agent, model_reply("Sure, we open at 11.", lead_question="Your email?"))

        assert reply.message == "Sure, we open at 11."

def finished_turn(agent: ChatAgent, reply: ChatResponse) -> ChatResponse:
    """Run the end of a turn on a reply the model has already produced."""
    agent.knowledge_tool = None
    chat_repo = Mock()
    chat_repo.create_message.return_value = SimpleNamespace(id=1)
    with patch('app.agents.chat_agent.parse_response_content', return_value=reply):
        return asyncio.run(agent._finish_turn(
            Mock(), None, str(uuid4()), agent.org_id, agent.agent_id, agent.customer_id,
            Mock(), chat_repo))


def model_reply(message: str, **fields) -> ChatResponse:
    return ChatResponse(message=message, transfer_to_human=False, end_chat=False,
                        request_rating=False, create_ticket=False, **fields)


class TestLeadQuestionOnTheTurn:
    def test_an_answered_turn_carries_the_ask(self):
        reply = finished_turn(build_agent(), model_reply(
            "Fries with ranch dust are 5.90 €.", lead_question="What's your email?"))

        assert reply.message == "Fries with ranch dust are 5.90 €.\n\nWhat's your email?"

    def test_a_turn_that_could_not_answer_does_not(self):
        miss = "I couldn't find the price for fries with ranch dust in the menu information I have."
        reply = finished_turn(build_agent(), model_reply(
            miss, lead_question="What's your name?", could_not_answer=True))

        assert reply.message == miss
        assert reply.lead_question is None


MARKER = "THE VISITOR HAS TYPED A LONG NUMBER"


class TestANumberAlreadyTyped:
    """"2 pm mana luis 99990123" was answered with "what's your WhatsApp number?"."""

    @staticmethod
    def instructions_after_a_turn(agent, messages=None, error=None):
        repo = MagicMock()
        repo.return_value.get_customer_messages.return_value = messages
        repo.return_value.get_customer_messages.side_effect = error
        with patch('app.agents.chat_agent.ChatRepository', repo), \
             patch('app.agents.chat_agent.SessionLocal', MagicMock()), \
             patch('app.agents.chat_agent.run_with_overflow_recovery', AsyncMock(return_value="ok")):
            assert asyncio.run(agent._arun("hi", agent.session_id)) == "ok"
        return agent.agent.instructions, repo.return_value.get_customer_messages

    def test_the_agent_is_reminded(self):
        instructions, _ = self.instructions_after_a_turn(build_agent(), ["2 pm mana luis 99990123"])

        assert MARKER in instructions

    def test_the_note_does_not_pile_up_or_outlive_its_turn(self):
        agent = build_agent()
        before = agent.agent.instructions
        self.instructions_after_a_turn(agent, ["99990123"])
        twice, _ = self.instructions_after_a_turn(agent, ["99990123"])

        assert twice.count(MARKER) == 1
        assert self.instructions_after_a_turn(agent, ["hello"])[0] == before

    def test_a_failed_read_does_not_cost_the_reply(self):
        agent = build_agent()
        before = agent.agent.instructions

        assert self.instructions_after_a_turn(agent, error=RuntimeError("db down"))[0] == before

    @pytest.mark.parametrize("off", ["captured", "switch"])
    def test_nothing_is_read_when_no_lead_is_pending_or_it_is_off(self, off, monkeypatch):
        agent = build_agent()
        if off == "captured":
            agent.lead_already_captured = True
        else:
            monkeypatch.setattr(settings, "AGENT_LEAD_KNOWS_GIVEN_NUMBER", False)
        instructions, read = self.instructions_after_a_turn(agent, ["99990123"])

        assert MARKER not in instructions
        read.assert_not_called()
