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
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from agno.models.response import ToolExecution

from app.agents.host_actions.turns import PausedTurn
from app.api import widget_actions, widget_chat
from app.models.schemas.agent_action import AgentActionCreate
from app.repositories.agent_action import AgentActionRepository
from app.repositories.agent_action_call import AgentActionCallRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services import host_action_runtime, widget_journeys, widget_reply
from tests.socket_db import serve_socket_db


@pytest.fixture
def sio(monkeypatch):
    mock = MagicMock()
    mock.emit = AsyncMock()
    mock.save_session = AsyncMock()
    mock.get_session = AsyncMock()
    for module in (widget_actions, widget_chat, widget_reply, host_action_runtime, widget_journeys):
        monkeypatch.setattr(module, "sio", mock)
    return mock


@pytest.fixture
def socket_session(db, monkeypatch, test_widget, test_customer, test_ai_config, sio):
    serve_socket_db(monkeypatch, db)
    monkeypatch.setattr(widget_actions, "session_off_loop", AsyncMock(return_value=db))
    monkeypatch.setattr(widget_actions, "close_session", lambda _db: None)
    session_id = uuid4()
    SessionToAgentRepository(db).create_session(
        session_id=session_id, agent_id=test_widget.agent_id,
        customer_id=test_customer.id, organization_id=test_widget.organization_id,
    )
    data = {
        "widget_id": str(test_widget.id), "org_id": str(test_widget.organization_id),
        "agent_id": str(test_widget.agent_id), "customer_id": str(test_customer.id),
        "session_id": str(session_id), "ai_config": test_ai_config,
    }
    sio.get_session.return_value = data
    return data


@pytest.fixture
def open_page(db, test_widget):
    return AgentActionRepository(db).create(test_widget.organization_id, test_widget.agent_id, AgentActionCreate(
        name="open_page", label="Go to a page", description="Navigates."))


def _emitted(sio, event):
    return [c.args[1] for c in sio.emit.call_args_list if c.args[0] == event]


@pytest.mark.asyncio
async def test_actions_are_refused_off_allowed_domains(sio, socket_session, open_page):
    await widget_actions.handle_actions_available("sid", {"names": ["open_page"], "host_origin": "https://x.example"})
    assert _emitted(sio, "actions_ready") == [{"names": []}]
    assert socket_session[host_action_runtime.OFFERED_KEY] == []


@pytest.mark.asyncio
async def test_actions_are_offered_on_an_allowed_domain(db, sio, socket_session, open_page, test_widget):
    test_widget.allowed_domains = ["app.example.com"]
    db.commit()
    await widget_actions.handle_actions_available(
        "sid", {"names": ["open_page", "ghost", 7], "host_origin": "https://app.example.com"})
    assert _emitted(sio, "actions_ready") == [{"names": ["open_page"]}]


@pytest.mark.asyncio
async def test_bad_payloads_offer_nothing(db, sio, socket_session, open_page, test_widget):
    test_widget.allowed_domains = ["app.example.com"]
    db.commit()
    await widget_actions.handle_actions_available("sid", {"names": "open_page", "host_origin": "https://app.example.com"})
    await widget_actions.handle_actions_available("sid", None)
    assert _emitted(sio, "actions_ready") == [{"names": []}, {"names": []}]


@pytest.mark.asyncio
async def test_set_context_is_cleaned(sio, socket_session):
    await widget_actions.handle_set_context("sid", {"context": {"plan": "free", "bad key": 1, "deep": {}}})
    assert socket_session["host_context"] == {"plan": "free"}


@pytest.mark.asyncio
async def test_unauthenticated_sockets_are_refused(sio):
    sio.get_session.return_value = {}
    await widget_actions.handle_set_context("sid", {"context": {"a": 1}})
    await widget_actions.handle_action_result("sid", {"call_id": "c", "status": "ok"})
    assert [e["type"] for e in _emitted(sio, "error")] == ["auth_error", "auth_error"]


@pytest.mark.asyncio
async def test_a_paused_reply_waits_for_the_page(db, sio, socket_session, open_page, monkeypatch):
    socket_session[host_action_runtime.OFFERED_KEY] = ["open_page"]
    monkeypatch.setattr(widget_chat, "_own_session", lambda repo, s, active_only=True: MagicMock(
        session_id=socket_session["session_id"], status=widget_chat.SessionStatus.OPEN,
        user_id=None, workflow_id=None, agent_id=socket_session["agent_id"]))
    monkeypatch.setattr(widget_chat, "notify_new_chat", AsyncMock())
    agent = MagicMock()
    agent.agent.session_id = socket_session["session_id"]
    agent.safe_cleanup_mcp_tools = AsyncMock()
    agent.get_response = AsyncMock(return_value=PausedTurn(run_id="r1", calls=[ToolExecution(
        tool_call_id="c1", tool_name="open_page", tool_args={"path": "/a"}, external_execution_required=True)]))
    create = AsyncMock(return_value=agent)
    monkeypatch.setattr(widget_chat, "create_widget_agent", create)

    await widget_chat.handle_widget_chat("sid", {"message": "Open billing"})

    assert create.call_args.args[0]["host_action_functions"][0].name == "open_page"
    [request] = _emitted(sio, "action_request")
    assert request["name"] == "open_page" and request["args"] == {"path": "/a"}
    assert _emitted(sio, "chat_response") == []

    # A second message while the page works on it is held back.
    await widget_chat.handle_widget_chat("sid", {"message": "Hello?"})
    assert [e["type"] for e in _emitted(sio, "error")] == ["action_pending"]
    assert agent.get_response.await_count == 1
    open_call = AgentActionCallRepository(db).open_call(UUID(socket_session["session_id"]))
    assert str(open_call.id) == request["call_id"]


@pytest.mark.asyncio
async def test_a_message_after_an_unanswered_action_first_finishes_that_reply(
        db, sio, socket_session, open_page, monkeypatch):
    socket_session[host_action_runtime.OFFERED_KEY] = ["open_page"]
    monkeypatch.setattr(widget_chat, "_own_session", lambda repo, s, active_only=True: MagicMock(
        session_id=socket_session["session_id"], status=widget_chat.SessionStatus.OPEN,
        user_id=None, workflow_id=None, agent_id=socket_session["agent_id"]))
    monkeypatch.setattr(widget_chat, "notify_new_chat", AsyncMock())
    resumed = AsyncMock()
    monkeypatch.setattr(host_action_runtime, "resume_reply", resumed)
    agent = MagicMock()
    agent.agent.session_id = socket_session["session_id"]
    agent.safe_cleanup_mcp_tools = AsyncMock()
    agent.get_response = AsyncMock(return_value=PausedTurn(run_id="r1", calls=[ToolExecution(
        tool_call_id="c1", tool_name="open_page", tool_args={}, external_execution_required=True)]))
    monkeypatch.setattr(widget_chat, "create_widget_agent", AsyncMock(return_value=agent))
    await widget_chat.handle_widget_chat("sid", {"message": "Open billing"})

    # The page never answers, and the visitor writes again once its time is up
    [call] = AgentActionCallRepository(db).batch("r1")
    call.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db.commit()
    agent.get_response.return_value = MagicMock(message="Hi")
    monkeypatch.setattr(widget_chat, "deliver_ai_reply", AsyncMock())
    await widget_chat.handle_widget_chat("sid", {"message": "Hello?"})

    assert _emitted(sio, "error") == []
    assert resumed.await_args.args[2] == "r1" and "c1" in resumed.await_args.args[3]
    assert [r.status for r in AgentActionCallRepository(db).batch("r1")] == ["abandoned"]
    assert agent.get_response.await_count == 2


@pytest.mark.asyncio
async def test_an_app_event_moves_the_journey_then_asks_for_a_reply(sio, socket_session, monkeypatch):
    synced = AsyncMock()
    queue = MagicMock()
    monkeypatch.setattr(widget_actions, "sync_journey", synced)
    monkeypatch.setattr(widget_actions.event_replies, "queue", queue)

    await widget_actions.handle_app_event("sid", {"event": "form_checked", "data": {"step": 3, "bad key": 1}})

    assert synced.await_args.kwargs["events"] == ["form_checked"]
    queue.assert_called_once_with("sid", socket_session["session_id"], "form_checked", {"step": 3})


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [{"event": "Bad Name"}, {"event": 3}, {}, "form_checked"])
async def test_an_app_event_with_a_bad_name_is_ignored(sio, socket_session, monkeypatch, data):
    queue = MagicMock()
    monkeypatch.setattr(widget_actions.event_replies, "queue", queue)
    await widget_actions.handle_app_event("sid", data)
    queue.assert_not_called()


@pytest.fixture
def set_behaviour(db, test_widget):
    """A page action that asks the visitor first (the setup assistant's handover switch)."""
    return AgentActionRepository(db).create(test_widget.organization_id, test_widget.agent_id, AgentActionCreate(
        name="set_behaviour", label="Change how the agent behaves", description="Turns handover on.",
        confirm="when_overwriting"))


async def _pause_on(db, sio, socket_session, monkeypatch, action_name):
    """A first message whose reply pauses on one call to `action_name`; the
    resumed reply is mocked. Returns the agent, the resume mock and the call."""
    socket_session[host_action_runtime.OFFERED_KEY] = [action_name]
    monkeypatch.setattr(widget_chat, "_own_session", lambda repo, s, active_only=True: MagicMock(
        session_id=socket_session["session_id"], status=widget_chat.SessionStatus.OPEN,
        user_id=None, workflow_id=None, agent_id=socket_session["agent_id"]))
    monkeypatch.setattr(widget_chat, "notify_new_chat", AsyncMock())
    monkeypatch.setattr(widget_chat, "deliver_ai_reply", AsyncMock())
    resumed = AsyncMock()
    monkeypatch.setattr(host_action_runtime, "resume_reply", resumed)
    agent = MagicMock()
    agent.agent.session_id = socket_session["session_id"]
    agent.safe_cleanup_mcp_tools = AsyncMock()
    agent.get_response = AsyncMock(return_value=PausedTurn(run_id="r1", calls=[ToolExecution(
        tool_call_id="c1", tool_name=action_name, tool_args={}, external_execution_required=True)]))
    monkeypatch.setattr(widget_chat, "create_widget_agent", AsyncMock(return_value=agent))
    await widget_chat.handle_widget_chat("sid", {"message": "Hand chats to me"})
    [call] = AgentActionCallRepository(db).batch("r1")
    agent.get_response.return_value = MagicMock(message="Sure")
    return agent, resumed, call


@pytest.mark.asyncio
async def test_a_message_written_past_a_confirm_card_closes_it_and_is_answered(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")

    await widget_chat.handle_widget_chat("sid", {"message": "yes, turn it on", "passed_card": str(call.id)})

    assert _emitted(sio, "error") == []
    db.refresh(call)
    assert call.status == "unanswered"
    # The paused reply is finished first, with no more actions, then the message is answered
    assert resumed.await_args.args[2] == "r1" and resumed.await_args.kwargs["final"] is True
    assert "instead of answering the confirm card" in resumed.await_args.args[3]["c1"]
    assert agent.get_response.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("passed", ["not-a-uuid", str(uuid4()), None])
async def test_a_message_naming_another_card_still_waits(db, sio, socket_session, set_behaviour, monkeypatch, passed):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")

    await widget_chat.handle_widget_chat("sid", {"message": "Hello?", "passed_card": passed})

    assert [e["type"] for e in _emitted(sio, "error")] == ["action_pending"]
    db.refresh(call)
    assert call.status == "pending" and resumed.await_count == 0 and agent.get_response.await_count == 1


@pytest.mark.asyncio
async def test_a_message_cannot_pass_over_an_action_the_page_is_running(
        db, sio, socket_session, open_page, monkeypatch):
    # open_page never asks: there is no card, so the page may be running it
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "open_page")

    await widget_chat.handle_widget_chat("sid", {"message": "Hello?", "passed_card": str(call.id)})

    assert [e["type"] for e in _emitted(sio, "error")] == ["action_pending"]
    db.refresh(call)
    assert call.status == "pending" and resumed.await_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("action_name, told", [
    ("set_behaviour", "did not answer the confirm card"),
    ("open_page", "No answer came back from the app"),
])
async def test_an_expired_card_is_not_reported_as_the_app_failing(
        db, sio, socket_session, set_behaviour, open_page, monkeypatch, action_name, told):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, action_name)
    call.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db.commit()

    await widget_chat.handle_widget_chat("sid", {"message": "Did it work?"})

    db.refresh(call)
    assert call.status == "abandoned"
    assert told in resumed.await_args.args[3]["c1"]
    assert agent.get_response.await_count == 2


async def _approve_on_page(db, call):
    """The visitor says yes to a page action's card; the page starts it."""
    await widget_actions.handle_action_approved("sid", {"call_id": str(call.id)})
    db.refresh(call)


@pytest.mark.asyncio
async def test_an_approved_card_is_running_and_cannot_be_passed_over(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    await _approve_on_page(db, call)
    assert call.status == "pending" and call.confirmed is True

    # Another tab still showing the card: the page is running it, so the message waits
    await widget_chat.handle_widget_chat("sid", {"message": "Hello?", "passed_card": str(call.id)})

    assert [e["type"] for e in _emitted(sio, "error")] == ["action_pending"]
    db.refresh(call)
    assert call.status == "pending" and resumed.await_count == 0


@pytest.mark.asyncio
async def test_an_approved_call_that_never_reports_back_may_have_run(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    await _approve_on_page(db, call)
    call.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db.commit()

    await widget_chat.handle_widget_chat("sid", {"message": "Did it work?"})

    db.refresh(call)
    assert call.status == "abandoned"
    told = resumed.await_args.args[3]["c1"]
    assert "may not have run" in told and "did not answer the confirm card" not in told


@pytest.mark.asyncio
async def test_a_card_passed_over_once_a_person_answers_is_closed_without_an_ai_reply(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    # A teammate took the chat over while the card waited
    monkeypatch.setattr(widget_chat, "_own_session", lambda repo, s, active_only=True: MagicMock(
        session_id=socket_session["session_id"], status=widget_chat.SessionStatus.OPEN,
        user_id=uuid4(), workflow_id=None, agent_id=socket_session["agent_id"]))

    await widget_chat.handle_widget_chat("sid", {"message": "Hello?", "passed_card": str(call.id)})

    db.refresh(call)
    assert call.status == "unanswered"
    assert resumed.await_count == 0 and agent.get_response.await_count == 1


@pytest.mark.asyncio
async def test_two_messages_sent_together_past_a_card_are_answered_one_at_a_time(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, resumed, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    under_way, most_at_once = 0, 0

    async def _reply(**kwargs):
        nonlocal under_way, most_at_once
        under_way += 1
        most_at_once = max(most_at_once, under_way)
        await asyncio.sleep(0.05)
        under_way -= 1
        return MagicMock(message="Sure")

    agent.get_response = AsyncMock(side_effect=_reply)
    passed = {"passed_card": str(call.id)}

    await asyncio.gather(
        widget_chat.handle_widget_chat("sid", {"message": "What would that change?", **passed}),
        widget_chat.handle_widget_chat("sid", {"message": "And can I undo it?", **passed}))

    assert _emitted(sio, "error") == []
    assert agent.get_response.await_count == 2 and most_at_once == 1
    # Both named the card; its reply was finished once
    assert resumed.await_count == 1


@pytest.mark.asyncio
async def test_a_message_that_waited_for_a_reply_which_then_paused_is_held(
        db, sio, socket_session, set_behaviour, monkeypatch):
    agent, _, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    passed = {"passed_card": str(call.id)}

    async def _pause_again(**kwargs):
        await asyncio.sleep(0.05)
        return PausedTurn(run_id="r2", calls=[ToolExecution(
            tool_call_id="c2", tool_name="set_behaviour", tool_args={}, external_execution_required=True)])

    agent.get_response = AsyncMock(side_effect=_pause_again)

    await asyncio.gather(
        widget_chat.handle_widget_chat("sid", {"message": "Do it differently", **passed}),
        widget_chat.handle_widget_chat("sid", {"message": "Hello?", **passed}))

    assert agent.get_response.await_count == 1
    assert [e["type"] for e in _emitted(sio, "error")] == ["action_pending"]


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [None, {}, {"call_id": 7}, {"call_id": "not-a-uuid"}, {"call_id": str(uuid4())}])
async def test_an_approval_naming_no_open_call_changes_nothing(
        db, sio, socket_session, set_behaviour, monkeypatch, data):
    _, _, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")

    await widget_actions.handle_action_approved("sid", data)

    db.refresh(call)
    assert call.status == "pending" and call.confirmed is None


@pytest.mark.asyncio
async def test_a_message_waits_for_the_whole_of_a_resumed_reply(
        db, sio, socket_session, set_behaviour, monkeypatch):
    finish_run = host_action_runtime.resume_reply
    agent, _, call = await _pause_on(db, sio, socket_session, monkeypatch, "set_behaviour")
    monkeypatch.setattr(host_action_runtime, "resume_reply", finish_run)
    order = []
    resuming = MagicMock(safe_cleanup_mcp_tools=AsyncMock(), turn_events=None)

    async def _build(*args):
        await asyncio.sleep(0.05)  # the second message comes in before the run goes on
        return resuming

    async def _finish(*args, **kwargs):
        order.append("not done")
        return MagicMock(message="I did not change it.")

    async def _answer(**kwargs):
        order.append(kwargs["message"])
        return MagicMock(message="Sure")

    resuming.continue_response = _finish
    agent.get_response = AsyncMock(side_effect=_answer)
    monkeypatch.setattr(host_action_runtime, "build_widget_agent", _build)
    monkeypatch.setattr(host_action_runtime, "deliver_ai_reply", AsyncMock())
    passed = {"passed_card": str(call.id)}

    await asyncio.gather(
        widget_chat.handle_widget_chat("sid", {"message": "First", **passed}),
        widget_chat.handle_widget_chat("sid", {"message": "Second", **passed}))

    assert order[0] == "not done" and sorted(order[1:]) == ["First", "Second"]
