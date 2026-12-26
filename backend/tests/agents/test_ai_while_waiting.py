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

The AI's own side of a handover: where the chat goes with no team chosen, and
what it is told and may do while the chat waits for someone.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest

from app.agents import chat_agent
from app.agents.chat_agent import ChatAgent
from app.agents.reach_the_team import OFFER_THE_TEAM, TEAM_WILL_CONFIRM
from app.models.schemas.chat import ChatResponse, TransferReasonType
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.models.user import UserGroup
from app.repositories.chat import ChatRepository
from app.services.waiting_for_team import QUEUED_FOR_HUMAN_NOTICE
from tests.agents.prompt_matrix import build_agent, flat_prompt
from tests.agents.test_chat_agent_tools_with_transfer import finished_turn

ABILITY = "ability to transfer this conversation to a human agent"
ALREADY_WAITING = "You have already handed this conversation to the team."
TICKETS_BESIDE_HANDOVER = "Only create a ticket if the customer asks for one"


def waiting_agent(**setup) -> ChatAgent:
    with patch.object(ChatAgent, "_waits_for_team", staticmethod(lambda db, session_id: True)):
        return build_agent(transfer=True, **setup)


class TestPrompt:
    def test_it_is_told_the_chat_already_waits(self):
        prompt = flat_prompt(waiting_agent(groups=["support"]))
        assert ALREADY_WAITING in prompt
        assert ABILITY not in prompt
        assert OFFER_THE_TEAM not in prompt and TEAM_WILL_CONFIRM in prompt

    def test_its_tools_come_with_no_handover_rules(self):
        prompt = flat_prompt(waiting_agent(ticketing=True, shopify=True))
        assert "Before you call any tool, decide" not in prompt
        # The team has it: a ticket for the same thing would be a second queue
        assert TICKETS_BESIDE_HANDOVER in prompt

    def test_an_open_chat_is_not(self):
        assert ALREADY_WAITING not in flat_prompt(build_agent(transfer=True))


class TestReply:
    @staticmethod
    def finished(**fields) -> ChatResponse:
        reply = ChatResponse(**{"message": "We open at 9.", "transfer_to_human": False, "end_chat": False,
                                "request_rating": False, "create_ticket": False, **fields})
        return finished_turn(waiting_agent(), reply)

    def test_it_does_not_close_a_chat_the_team_still_has_to_answer(self):
        reply = self.finished(end_chat=True, request_rating=True)
        assert (reply.message, reply.end_chat, reply.request_rating) == ("We open at 9.", False, False)

    @pytest.mark.parametrize("message,sent", [("We open at 9.", "We open at 9."), ("", QUEUED_FOR_HUMAN_NOTICE)])
    def test_a_second_handover_is_only_its_words(self, message, sent):
        reply = self.finished(message=message, transfer_to_human=True)
        assert (reply.message, reply.transfer_to_human) == (sent, False)


@pytest.fixture
def chat(db, test_organization, test_agent, test_customer) -> SessionToAgent:
    session = SessionToAgent(session_id=uuid4(), agent_id=test_agent.id, customer_id=test_customer.id,
                             organization_id=test_organization.id, status=SessionStatus.OPEN)
    db.add(session)
    db.commit()
    return session


@pytest.fixture
def group(db, test_organization):
    def create(*users):
        team = UserGroup(id=uuid4(), name="Support", organization_id=test_organization.id)
        team.users.extend(users)
        db.add(team)
        db.commit()
        return team
    return create


async def hand_over(db, chat, groups, **kwargs):
    """Run the agent's handover; returns the ids of whoever was notified."""
    agent = ChatAgent.__new__(ChatAgent)
    agent.agent_data = SimpleNamespace(groups=groups)
    agent.api_key = agent.model_name = agent.model_type = agent.base_url = None
    agent.store_handover_reply = Mock()
    notify = AsyncMock()
    with patch.object(chat_agent, "notify_chat_event", notify), \
         patch.object(chat_agent, "get_agent_availability_response",
                      AsyncMock(return_value={"message": "One moment", "transfer_to_human": True})):
        await agent._handle_transfer(
            response_content=ChatResponse(
                message="", transfer_to_human=True, transfer_reason=TransferReasonType.DIRECT_REQUEST,
                transfer_description=None, end_chat=False, request_rating=False, create_ticket=False),
            session_id=chat.session_id, org_id=chat.organization_id, agent_id=chat.agent_id,
            customer_id=chat.customer_id, db=db, chat_repo=ChatRepository(db), **kwargs)
    db.refresh(chat)
    return notify.await_args.kwargs["user_ids"]


class TestHandover:
    @pytest.mark.asyncio
    async def test_a_team_with_someone_in_it_gets_the_chat(self, db, chat, group, test_user):
        team = group(test_user)
        assert await hand_over(db, chat, [group(), team]) == [test_user.id]
        assert chat.status == SessionStatus.TRANSFERRED
        assert chat.group_id == team.id
        assert chat.ai_answers_while_waiting is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("with_empty_team", [False, True])
    async def test_with_nobody_in_a_team_it_waits_for_everyone(self, db, chat, group, test_user, with_empty_team):
        with patch("app.services.handover_team.unassigned_chat_viewers", return_value=[test_user]):
            told = await hand_over(db, chat, [group()] if with_empty_team else [])
        assert told == [test_user.id]
        assert chat.status == SessionStatus.TRANSFERRED
        assert chat.group_id is None  # everyone's queue in the inbox

    @pytest.mark.asyncio
    async def test_a_workflows_handover_leaves_the_ai_out(self, db, chat, group, test_user):
        team = group(test_user)
        with patch("app.agents.chat_agent.GroupRepository"):
            await hand_over(db, chat, [], transfer_group_id=str(team.id), from_workflow=True)
        assert chat.group_id == team.id
        assert chat.ai_answers_while_waiting is False
