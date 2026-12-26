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

The website chat while a handover waits: the AI answers on, the team still
hears of each message, and a person who takes the chat has it to themselves.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.api import widget_chat
from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.chat import ChatRepository
from app.services import host_action_runtime, widget_reply
from app.services.conversation_token import VERIFIED_SCOPE
from tests.socket_db import serve_socket_db

HOLDING_LINE = "Our team is away right now."


@pytest.fixture
def sio(monkeypatch):
    mock = MagicMock()
    for name in ("emit", "save_session", "get_session"):
        setattr(mock, name, AsyncMock())
    for module in (widget_chat, widget_reply, host_action_runtime):
        monkeypatch.setattr(module, "sio", mock)
    return mock


@pytest.fixture
def waiting(db, test_widget, test_ai_config, test_customer, sio, monkeypatch) -> SessionToAgent:
    """A chat the AI handed over, with the visitor connected to it."""
    session = SessionToAgent(session_id=uuid4(), customer_id=test_customer.id, agent_id=test_widget.agent_id,
                             organization_id=test_widget.organization_id, status=SessionStatus.TRANSFERRED)
    session.ai_answers_while_waiting = True
    db.add(session)
    db.commit()
    store(db, session, "I want a refund", "user")
    store(db, session, "Let me get the team", "bot")
    serve_socket_db(monkeypatch, db)
    sio.get_session.return_value = {
        "widget_id": str(test_widget.id), "org_id": str(test_widget.organization_id),
        "agent_id": str(test_widget.agent_id), "customer_id": str(test_customer.id),
        "session_id": str(session.session_id), "ai_config": test_ai_config, "conversation_scope": VERIFIED_SCOPE,
    }
    return session


@pytest.fixture
def ai(db, waiting, monkeypatch):
    """The model, answering "We open at 9." and storing both messages as the real one does."""
    agent = MagicMock(last_bot_message_id=None, last_handover=None, last_ui_extras={})
    agent.safe_cleanup_mcp_tools = AsyncMock()

    async def answer(message, **_):
        agent.last_user_message_id = store(db, waiting, message, "user").id
        agent.last_bot_message_id = store(db, waiting, "We open at 9.", "bot").id
        return reply()
    agent.get_response = AsyncMock(side_effect=answer)
    monkeypatch.setattr(widget_chat, "create_widget_agent", AsyncMock(return_value=agent))
    return agent


@pytest.fixture
def team_told(monkeypatch):
    notify = AsyncMock()
    monkeypatch.setattr(widget_chat, "notify_customer_message", notify)
    return notify


@pytest.fixture(autouse=True)
def holding_line(monkeypatch):
    monkeypatch.setattr(widget_chat, "QUEUED_FOR_HUMAN_NOTICE", HOLDING_LINE)


def reply(**fields):
    from app.models.schemas.chat import ChatResponse
    return ChatResponse(**{"message": "We open at 9.", "transfer_to_human": False, "end_chat": False,
                           "request_rating": False, "create_ticket": False, **fields})


def store(db, session, message, kind):
    return ChatRepository(db).create_message({
        "message": message, "message_type": kind, "session_id": str(session.session_id),
        "organization_id": str(session.organization_id), "agent_id": str(session.agent_id),
        "customer_id": str(session.customer_id)})


def sent(sio):
    return [c.args[1]["message"] for c in sio.emit.call_args_list if c.args[0] == "chat_response"]


async def ask(text="When do you open?", **data):
    await widget_chat.handle_widget_chat("visitor", {"message": text, **data})


@pytest.mark.asyncio
async def test_the_ai_answers_and_the_team_is_told(db, waiting, ai, sio, team_told):
    await ask()

    assert sent(sio) == ["We open at 9."]
    db.refresh(waiting)
    assert waiting.status == SessionStatus.TRANSFERRED  # still in the team's queue
    team_told.assert_awaited_once()
    assert team_told.await_args.args[2].message == "When do you open?"


@pytest.mark.asyncio
async def test_a_chat_a_teammate_or_workflow_queued_gets_no_ai(db, waiting, ai, sio, team_told):
    waiting.ai_answers_while_waiting = False
    db.commit()
    await ask()

    ai.get_response.assert_not_awaited()
    assert sent(sio) == [HOLDING_LINE]
    team_told.assert_awaited_once()


@pytest.mark.asyncio
async def test_past_the_reply_limit_the_message_still_reaches_the_team(db, waiting, ai, sio, team_told):
    """An open chat refuses the message unstored; the team would never see it."""
    with patch.object(widget_chat, "refusal_for", AsyncMock(return_value="over")):
        await ask()

    ai.get_response.assert_not_awaited()
    assert sent(sio) == [HOLDING_LINE]
    assert team_told.await_args.args[2].message == "When do you open?"


@pytest.mark.asyncio
async def test_a_file_is_for_the_team(db, waiting, ai, sio, team_told):
    with patch.object(widget_chat, "attachment_refusal", lambda *a: None), \
         patch.object(widget_chat, "attachment_types", lambda *a: ()), \
         patch.object(widget_chat, "collect_files", AsyncMock(return_value=[{"name": "receipt.png"}])), \
         patch.object(widget_chat, "attach_files") as attached:
        await ask("Here is my receipt", files=[{"name": "receipt.png"}])

    ai.get_response.assert_not_awaited()
    attached.assert_called_once()
    team_told.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_person_taking_the_chat_meanwhile_is_not_talked_over(db, waiting, ai, sio, team_told, test_user):
    answer = ai.get_response.side_effect

    async def answer_as_they_take_it(message, **kwargs):
        response = await answer(message, **kwargs)
        waiting.user_id = test_user.id
        waiting.status = SessionStatus.OPEN
        db.commit()
        return response
    ai.get_response.side_effect = answer_as_they_take_it
    await ask()

    assert sent(sio) == []
    messages = [m.message for m in db.query(ChatHistory).order_by(ChatHistory.id)]
    assert messages[-1] == "When do you open?"  # nor is the unsent reply in the inbox


@pytest.mark.asyncio
async def test_a_reply_a_person_overtook_neither_closes_the_chat_nor_loses_the_lead(db, waiting, sio, test_user):
    waiting.user_id = test_user.id
    waiting.status = SessionStatus.OPEN
    db.commit()
    session = sio.get_session.return_value
    with patch.object(widget_reply, "record_lead_from_response",
                      return_value=SimpleNamespace(customer_id=session["customer_id"])) as lead:
        await widget_reply.deliver_ai_reply("visitor", session, reply(end_chat=True, request_lead_capture=True), db)

    lead.assert_called_once()
    db.refresh(waiting)
    assert waiting.status == SessionStatus.OPEN
