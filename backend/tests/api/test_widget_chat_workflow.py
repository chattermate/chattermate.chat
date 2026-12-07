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

import pytest
from unittest.mock import Mock, MagicMock, patch, AsyncMock
from app.models.agent import Agent, AgentType
from app.services import host_action_runtime, widget_reply
from app.models.chat_history import ChatHistory
from app.models.workflow import Workflow, WorkflowStatus
from app.models.workflow_node import WorkflowNode, NodeType
from app.services.workflow_execution import WorkflowExecutionService
from app.models.organization import Organization
from app.models.user import User
from uuid import UUID, uuid4
from app.services.conversation_token import VERIFIED_SCOPE
from tests.socket_db import serve_socket_db


@pytest.fixture
def test_organization(db):
    """Create a test organization"""
    organization = Organization(
        id=uuid4(),
        name="Test Organization",
        domain="test.com"
    )
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization


@pytest.fixture
def test_user(db, test_organization):
    """Create a test user"""
    user = User(
        id=uuid4(),
        email="test@example.com",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=test_organization.id,
        full_name="Test User"
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def test_agent(db, test_organization):
    """Create a test agent with workflow enabled"""
    agent = Agent(
        id=uuid4(),
        name="Test Agent",
        display_name="Test Agent",
        description="Test agent with workflow",
        agent_type=AgentType.CUSTOMER_SUPPORT,
        instructions=["Test instruction"],
        is_active=True,
        organization_id=test_organization.id,
        use_workflow=True
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@pytest.fixture
def test_workflow(db, test_organization, test_agent, test_user):
    """Create a test workflow"""
    workflow = Workflow(
        id=uuid4(),
        name="Test Workflow",
        description="Test workflow",
        status=WorkflowStatus.PUBLISHED,
        version=1,
        is_template=False,
        default_language="en",
        canvas_data={
            "nodes": [
                {
                    "id": "start",
                    "type": "start",
                    "data": {"label": "Start"}
                }
            ]
        },
        settings={},
        organization_id=test_organization.id,
        agent_id=test_agent.id,
        created_by=test_user.id
    )
    db.add(workflow)
    db.commit()
    db.refresh(workflow)
    
    # Update agent to use this workflow
    test_agent.active_workflow_id = workflow.id
    db.commit()
    
    return workflow


class TestWidgetChatWorkflow:
    
    def test_agent_has_workflow_enabled(self, test_agent, test_workflow):
        """Test that the agent has workflow properly configured"""
        assert test_agent.use_workflow is True
        assert test_agent.active_workflow_id == test_workflow.id
    
    def test_workflow_is_published(self, test_workflow):
        """Test that the workflow is in published status"""
        assert test_workflow.status == WorkflowStatus.PUBLISHED
        assert test_workflow.canvas_data is not None
        assert "nodes" in test_workflow.canvas_data
    
    @pytest.mark.asyncio
    async def test_workflow_execution_service_mock(self, test_agent, test_workflow):
        """Test that WorkflowExecutionService can be mocked properly"""
        from app.services.workflow_execution import WorkflowExecutionService
        
        with patch.object(WorkflowExecutionService, '__init__', return_value=None) as mock_init, \
             patch.object(WorkflowExecutionService, 'execute_workflow', new_callable=AsyncMock) as mock_execute:
            
            mock_execute.return_value = {
                "success": True,
                "message": "Workflow executed",
                "next_node": None
            }
            
            # Create service instance
            service = WorkflowExecutionService(None)
            
            # Call execute_workflow
            result = await service.execute_workflow(
                session_id="test_session",
                message="Hello",
                agent_id=test_agent.id,
                workflow_id=test_workflow.id
            )
            
            # Verify the mock was called and returned expected result
            mock_execute.assert_called_once()
            assert result["success"] is True
            assert result["message"] == "Workflow executed"
    
    def test_workflow_data_structure(self, test_workflow):
        """Test that workflow has proper data structure"""
        assert isinstance(test_workflow.canvas_data, dict)
        assert "nodes" in test_workflow.canvas_data
        assert len(test_workflow.canvas_data["nodes"]) >= 1
        
        # Check first node structure
        first_node = test_workflow.canvas_data["nodes"][0]
        assert "id" in first_node
        assert "type" in first_node
        assert "data" in first_node
    
    def test_agent_workflow_relationship(self, test_agent, test_workflow):
        """Test the relationship between agent and workflow"""
        assert test_agent.active_workflow_id == test_workflow.id
        assert test_workflow.agent_id == test_agent.id
        assert test_agent.organization_id == test_workflow.organization_id


@pytest.fixture
def one_message_session(db, test_workflow, test_agent, test_customer, test_ai_config, monkeypatch):
    """A widget session on a workflow that is a single MESSAGE node."""
    from app.api import widget_chat
    from app.services import message_delivery
    from app.repositories.session_to_agent import SessionToAgentRepository

    db.add(WorkflowNode(
        id=uuid4(),
        workflow_id=test_workflow.id,
        node_type=NodeType.MESSAGE,
        name="Greeting",
        config={"message_text": "Hello from the workflow"},
    ))
    db.commit()

    session_id = uuid4()
    active_session = SessionToAgentRepository(db).create_session(
        session_id=session_id,
        agent_id=test_agent.id,
        customer_id=test_customer.id,
        organization_id=test_agent.organization_id,
    )
    assert active_session.workflow_id == test_workflow.id

    sio = MagicMock()
    sio.emit = AsyncMock()
    sio.get_session = AsyncMock(return_value={
        "widget_id": str(uuid4()),
        "org_id": str(test_agent.organization_id),
        "agent_id": str(test_agent.id),
        "customer_id": str(test_customer.id),
        "session_id": str(session_id),
        "ai_config": test_ai_config,
        # A keyless session is resumed by a token the embedding app vouched for.
        "conversation_scope": VERIFIED_SCOPE,
    })
    monkeypatch.setattr(widget_chat, "sio", sio)
    monkeypatch.setattr(widget_reply, "sio", sio)
    monkeypatch.setattr(host_action_runtime, "sio", sio)
    monkeypatch.setattr(message_delivery, "sio", sio)
    serve_socket_db(monkeypatch, db)
    monkeypatch.setattr(widget_chat, "notify_new_chat", AsyncMock())
    return sio, str(session_id)


def _chat_responses(sio):
    return [c.args[1]["message"] for c in sio.emit.call_args_list if c.args[0] == "chat_response"]


def _stored_bot_messages(db, session_id):
    return [m.message for m in db.query(ChatHistory).filter(
        ChatHistory.session_id == UUID(session_id), ChatHistory.message_type == "bot").all()]


class TestOneMessageWorkflowIsSentOnce:
    """A workflow ending on a MESSAGE node used to send and store that message
    twice: once as an intermediate message and once as the final reply."""

    @pytest.mark.asyncio
    async def test_on_load(self, db, one_message_session):
        from app.api import widget_chat
        sio, session_id = one_message_session

        await widget_chat.handle_get_workflow_state("test_sid")

        assert _chat_responses(sio) == ["Hello from the workflow"]
        states = [c.args[1] for c in sio.emit.call_args_list if c.args[0] == "workflow_state"]
        assert [(s["type"], s["message"]) for s in states] == [("message", "Hello from the workflow")]
        assert _stored_bot_messages(db, session_id) == ["Hello from the workflow"]

    @pytest.mark.asyncio
    async def test_on_load_the_greeting_carries_its_row_id(self, db, one_message_session):
        # The widget may be reading its history as the greeting is stored; the id
        # is how it knows the live greeting and the history's copy are one message
        from app.api import widget_chat
        sio, session_id = one_message_session

        await widget_chat.handle_get_workflow_state("test_sid")

        sent = [c.args[1] for c in sio.emit.call_args_list if c.args[0] == "chat_response"]
        stored = db.query(ChatHistory).filter(
            ChatHistory.session_id == UUID(session_id), ChatHistory.message_type == "bot").one()
        assert [m["message_id"] for m in sent] == [stored.id]

    @pytest.mark.asyncio
    async def test_when_the_widget_asks_twice_at_once(self, db, one_message_session, monkeypatch):
        from app.api import widget_chat
        sio, session_id = one_message_session

        async def session_after_a_wait():
            await asyncio.sleep(0)  # as the real checkout does, off the loop
            return db
        monkeypatch.setattr(widget_chat, "session_off_loop", session_after_a_wait)
        start_workflow = WorkflowExecutionService.execute_workflow

        async def start_after_a_wait(self, **kwargs):
            await asyncio.sleep(0)  # starting a workflow awaits real work
            return await start_workflow(self, **kwargs)
        monkeypatch.setattr(WorkflowExecutionService, "execute_workflow", start_after_a_wait)

        await asyncio.gather(widget_chat.handle_get_workflow_state("sid_a"),
                             widget_chat.handle_get_workflow_state("sid_b"))

        assert _chat_responses(sio) == ["Hello from the workflow"]
        assert _stored_bot_messages(db, session_id) == ["Hello from the workflow"]

    @pytest.mark.asyncio
    async def test_on_first_message(self, db, one_message_session):
        from app.api import widget_chat
        sio, session_id = one_message_session

        await widget_chat.handle_widget_chat("test_sid", {"message": "hi"})

        assert _chat_responses(sio) == ["Hello from the workflow"]
        assert _stored_bot_messages(db, session_id) == ["Hello from the workflow"]

class TestWorkflowHandOverReply:
    """A workflow's hand-over reply reaches the visitor without the notes for the team."""

    @pytest.mark.asyncio
    async def test_reason_and_description_are_not_sent(self, one_message_session, monkeypatch):
        from app.api import widget_chat
        from app.services.workflow_chat import WorkflowChatService
        sio, session_id = one_message_session

        transfer = MagicMock(message="Connecting you to the team", transfer_to_human=True,
                             end_chat=False, request_rating=False,
                             transfer_reason=MagicMock(value="billing"),
                             transfer_description="Angry about a double charge; check Stripe.")
        monkeypatch.setattr(WorkflowChatService, "handle_workflow_chat", AsyncMock(return_value=transfer))

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        sent = [c.args[1] for c in sio.emit.call_args_list if c.args[0] == "chat_response"]
        assert len(sent) == 1
        assert sent[0]['message'] == 'Connecting you to the team'
        assert sent[0]['transfer_to_human'] is True
        assert 'transfer_reason' not in sent[0]
        assert 'transfer_description' not in sent[0]

    @pytest.mark.asyncio
    async def test_asks_for_contact_details_like_any_handover(self, db, test_customer, one_message_session,
                                                              monkeypatch):
        """#536: a workflow's handover asks for the visitor's email and name too."""
        from app.api import widget_chat
        from app.services.workflow_chat import WorkflowChatService
        sio, _session_id = one_message_session
        # An anonymous visitor: nothing to reach them by yet
        test_customer.email = f"{test_customer.id}@noemail.com"
        test_customer.full_name = None
        db.commit()

        transfer = MagicMock(message="Connecting you to the team", transfer_to_human=True,
                             end_chat=False, request_rating=False, transfer_reason=None)
        monkeypatch.setattr(WorkflowChatService, "handle_workflow_chat", AsyncMock(return_value=transfer))

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        events = [c.args[0] for c in sio.emit.call_args_list]
        assert events.index("chat_response") < events.index("display_form")
        form = next(c.args[1] for c in sio.emit.call_args_list if c.args[0] == "display_form")
        assert form['form_data']['form_type'] == 'contact'


class _UuidText(str):
    """A uuid's text that SQLite's uuid column can bind."""
    @property
    def hex(self):
        return UUID(self).hex


@pytest.fixture
def handover_session(db, test_workflow, test_agent, test_customer, test_ai_config, test_user, monkeypatch):
    """A widget session on a workflow that is a single handover node, routed to
    a team with someone online. Returns (sio, session_id, add_node)."""
    from app.api import widget_chat
    from app.agents import transfer_agent
    from app.models.user import UserGroup
    from app.repositories.session_to_agent import SessionToAgentRepository
    from app.services import message_delivery

    group = UserGroup(id=uuid4(), name="Support", organization_id=test_agent.organization_id)
    group.users.append(test_user)
    test_user.is_online = True
    db.add(group)
    db.commit()
    monkeypatch.setattr(transfer_agent, "is_within_business_hours", lambda org: True)
    # The node's group id is JSON text, which Postgres binds as a uuid. SQLite's
    # uuid column reads .hex, so the test hands it text that has one.
    from app.agents import chat_agent
    from app.agents.chat_agent import ChatAgent
    # The handover builds a real agent, whose run storage opens the app's own
    # Postgres engine: stub it, or the test needs a local Postgres (CI has none).
    monkeypatch.setattr(chat_agent, "EncryptedPostgresAgentStorage", MagicMock())
    hand_over = ChatAgent.handle_workflow_transfer
    monkeypatch.setattr(ChatAgent, "handle_workflow_transfer", lambda self, **kw: hand_over(
        self, **{**kw, "transfer_group_id": kw["transfer_group_id"] and _UuidText(kw["transfer_group_id"])}))

    def add_node(config):
        db.add(WorkflowNode(id=uuid4(), workflow_id=test_workflow.id, node_type=NodeType.HUMAN_TRANSFER,
                            name="To Support", config={"transfer_group_id": str(group.id), **config}))
        db.commit()

    session_id = uuid4()
    SessionToAgentRepository(db).create_session(
        session_id=session_id, agent_id=test_agent.id, customer_id=test_customer.id,
        organization_id=test_agent.organization_id)
    sio = MagicMock()
    sio.emit = AsyncMock()
    sio.get_session = AsyncMock(return_value={
        "widget_id": str(uuid4()),
        "org_id": str(test_agent.organization_id),
        "agent_id": str(test_agent.id),
        "customer_id": str(test_customer.id),
        "session_id": str(session_id),
        "ai_config": test_ai_config,
        "conversation_scope": VERIFIED_SCOPE,
    })
    for module in (widget_chat, widget_reply, host_action_runtime, message_delivery):
        monkeypatch.setattr(module, "sio", sio)
    serve_socket_db(monkeypatch, db)
    monkeypatch.setattr(widget_chat, "notify_new_chat", AsyncMock())
    return sio, str(session_id), add_node


def _sent_replies(sio):
    return [c.args[1] for c in sio.emit.call_args_list if c.args[0] == "chat_response"]


class TestWorkflowHandoverNode:
    """A handover node says its own line, with no model call, and the reply
    carries the live handover card."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("config", [
        {"transfer_rules": {"message": "Hold on, a person is coming."}},
        # Where the workflow builder saves it
        {"transfer_message": "Hold on, a person is coming."},
    ])
    async def test_sends_the_nodes_own_message(self, db, handover_session, monkeypatch, config):
        from app.api import widget_chat
        from app.agents.transfer_agent import TransferResponseAgent
        sio, session_id, add_node = handover_session
        add_node(config)
        model = AsyncMock()
        monkeypatch.setattr(TransferResponseAgent, "get_transfer_response", model)

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        model.assert_not_called()
        [reply] = _sent_replies(sio)
        assert reply["message"] == "Hold on, a person is coming."
        assert reply["transfer_to_human"] is True
        assert reply["handover"] == {"state": "connecting"}
        assert _stored_bot_messages(db, session_id) == ["Hold on, a person is coming."]
        stored = db.query(ChatHistory).filter(ChatHistory.session_id == UUID(session_id),
                                              ChatHistory.message_type == "bot").one()
        assert reply["message_id"] == stored.id
        assert stored.attributes["handover"] == {"state": "connecting"}

    @pytest.mark.asyncio
    async def test_asks_the_model_when_the_node_has_no_message(self, db, handover_session, monkeypatch):
        from app.api import widget_chat
        from app.agents.transfer_agent import TransferResponseAgent
        sio, session_id, add_node = handover_session
        add_node({"transfer_rules": {"message": "  "}})
        model = AsyncMock(return_value={"message": "Let me find someone for you.", "transfer_to_human": True})
        monkeypatch.setattr(TransferResponseAgent, "get_transfer_response", model)

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        model.assert_awaited_once()
        [reply] = _sent_replies(sio)
        assert reply["message"] == "Let me find someone for you."
        assert reply["handover"] == {"state": "connecting"}

    @pytest.mark.asyncio
    async def test_agent_with_no_team_still_stores_the_reply_with_its_card(self, db, handover_session,
                                                                           monkeypatch):
        """A node with no team falls back to the agent's default one. With none at
        all the reply was neither stored nor carried a card."""
        from app.api import widget_chat
        from app.models.session_to_agent import SessionToAgent
        from app.repositories.session_to_agent import SessionToAgentRepository
        sio, session_id, add_node = handover_session
        # The session id arrives as text, which SQLite's uuid column can't bind
        set_status = SessionToAgentRepository.update_session_status
        monkeypatch.setattr(SessionToAgentRepository, "update_session_status",
                            lambda self, sid, status: set_status(self, _UuidText(sid), status))
        add_node({"transfer_group_id": None, "transfer_message": "Hold on, a person is coming."})

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        [reply] = _sent_replies(sio)
        assert reply["message"] == "Hold on, a person is coming."
        # Nobody can take it yet: the "we'll get back to you" card
        assert reply["handover"] == {"state": "offline"}
        stored = db.query(ChatHistory).filter(ChatHistory.session_id == UUID(session_id),
                                              ChatHistory.message_type == "bot").one()
        assert stored.message == "Hold on, a person is coming."
        assert reply["message_id"] == stored.id
        assert stored.attributes["handover"] == {"state": "offline"}
        assert stored.attributes["workflow_transfer"] is True
        session = db.query(SessionToAgent).filter(SessionToAgent.session_id == UUID(session_id)).one()
        assert session.status.value == "transferred"

    @pytest.mark.asyncio
    async def test_a_deleted_team_hands_over_to_the_agents_own_team(self, db, handover_session, test_agent,
                                                                    monkeypatch):
        """A node still pointing at a deleted team used to get "unable to transfer"."""
        from app.api import widget_chat
        from app.models.session_to_agent import SessionToAgent
        from app.models.user import UserGroup
        from app.repositories.session_to_agent import SessionToAgentRepository
        sio, session_id, add_node = handover_session
        support = db.query(UserGroup).filter(UserGroup.name == "Support").one()
        test_agent.groups.append(support)
        db.commit()
        add_node({"transfer_group_id": str(uuid4()), "transfer_message": "Hold on, a person is coming."})
        # The agent reads its own groups through a session of its own
        from contextlib import nullcontext
        from app.agents import chat_agent
        monkeypatch.setattr(chat_agent, "SessionLocal", lambda: nullcontext(db))
        # The session id arrives as text, which SQLite's uuid column can't bind
        get_session = SessionToAgentRepository.get_session
        monkeypatch.setattr(SessionToAgentRepository, "get_session",
                            lambda self, sid: get_session(self, _UuidText(sid)))

        await widget_chat.handle_widget_chat("test_sid", {"message": "I want a person"})

        [reply] = _sent_replies(sio)
        assert reply["message"] == "Hold on, a person is coming."
        assert reply["handover"] == {"state": "connecting"}
        session = db.query(SessionToAgent).filter(SessionToAgent.session_id == UUID(session_id)).one()
        assert session.group_id == support.id

    @pytest.mark.asyncio
    async def test_other_errors_are_not_taken_for_a_missing_team(self, monkeypatch):
        """Only "no team to route to" is answered as an unrouted handover."""
        from app.agents.chat_agent import ChatAgent
        from app.services.workflow_chat import WorkflowChatService
        service = WorkflowChatService(Mock())
        session = {"agent_id": "agent", "ai_config": Mock(encrypted_api_key="k", model_name="m", model_type="openai", settings={})}
        result = Mock(transfer_group_id=None, message="Hold on.", transfer_reason=None,
                      transfer_description=None, handover_message="Hold on.")
        monkeypatch.setattr("app.services.workflow_chat.decrypt_api_key", lambda key: key)
        monkeypatch.setattr(ChatAgent, "create_async", AsyncMock(return_value=Mock(
            handle_workflow_transfer=AsyncMock(side_effect=ValueError("bad reason")),
            safe_cleanup_mcp_tools=AsyncMock())))

        with pytest.raises(ValueError, match="bad reason"):
            await service._handle_workflow_transfer(result, "s", "o", session, "c", Mock())
        assert service.reply_agent is None

