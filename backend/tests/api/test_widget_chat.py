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
from unittest.mock import AsyncMock, MagicMock, call, patch
from app.api import widget_chat
from app.services import host_action_runtime, widget_reply
from app.models.widget import Widget
from app.models.agent import Agent, AgentType
from app.models.ai_config import AIConfig, AIModelType
from app.models.customer import Customer
from app.models.organization import Organization
from app.models.user import User
from app.repositories.agent import AgentRepository
from app.repositories.widget import WidgetRepository
from app.models.schemas.widget import WidgetCreate
from app.core.security import encrypt_api_key
from uuid import UUID, uuid4
from tests.conftest import engine, TestingSessionLocal, create_tables, Base
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.chat import ChatRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services.agent_offline import DEFAULT_OFFLINE_MESSAGE
from app.services.human_routing import HUMAN_ONLY_ACK
from app.models.workflow import Workflow
from app.models.workflow_node import WorkflowNode, NodeType
from app.models.workflow_connection import WorkflowConnection
from app.models.rating import Rating
import datetime
from socketio.exceptions import ConnectionRefusedError as SocketRefused
from tests.socket_db import serve_socket_db

@pytest.fixture
def test_ai_config(db, test_organization) -> AIConfig:
    """Create a test AI config"""
    ai_config = AIConfig(
        organization_id=test_organization.id,
        model_type=AIModelType.OPENAI,
        model_name="gpt-4",
        encrypted_api_key=encrypt_api_key("test_key"),
        is_active=True
    )
    db.add(ai_config)
    db.commit()
    db.refresh(ai_config)
    return ai_config

@pytest.fixture
def test_agent(db, test_organization) -> Agent:
    """Create a test agent"""
    agent_repo = AgentRepository(db)
    agent = agent_repo.create_agent(
        name="Test Agent",
        agent_type=AgentType.CUSTOMER_SUPPORT,
        instructions=["Test instructions"],
        org_id=test_organization.id
    )
    return agent

@pytest.fixture
def test_widget(db, test_agent) -> Widget:
    """Create a test widget"""
    widget_repo = WidgetRepository(db)
    widget_create = WidgetCreate(
        name="Test Widget",
        agent_id=test_agent.id
    )
    widget = widget_repo.create_widget(
        widget=widget_create,
        organization_id=test_agent.organization_id
    )
    return widget

@pytest.fixture
def test_customer(db, test_organization) -> Customer:
    """Create a test customer"""
    customer = Customer(
        id=uuid4(),
        organization_id=test_organization.id,
        email="test.customer@example.com",
        full_name="Test Customer"
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer

@pytest.fixture
def test_user(db, test_organization) -> User:
    """Create a test user"""
    user = User(
        id=uuid4(),
        organization_id=test_organization.id,
        email="test.user@example.com",
        full_name="Test User",
        hashed_password=User.get_password_hash("test_password"),
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@pytest.fixture
def test_workflow(db, test_agent) -> Workflow:
    """Create a test workflow"""
    workflow = Workflow(
        id=uuid4(),
        name="Test Workflow",
        description="Test workflow description",
        organization_id=test_agent.organization_id,
        is_active=True
    )
    db.add(workflow)
    db.commit()
    db.refresh(workflow)
    return workflow

@pytest.fixture
def test_workflow_node(db, test_workflow) -> WorkflowNode:
    """Create a test workflow node"""
    node = WorkflowNode(
        id=uuid4(),
        workflow_id=test_workflow.id,
        node_type=NodeType.MESSAGE,
        name="Test Node",
        config={"message": "Hello from workflow"}
    )
    db.add(node)
    db.commit()
    db.refresh(node)
    return node


def _accept_conversation_token(monkeypatch):
    """Connect verifies the token to read its scope; these tests pass a literal."""
    monkeypatch.setattr(
        widget_chat,
        "verify_conversation_token",
        lambda token: {"jti": "test-jti", "customer_email": "visitor@example.com"},
    )


@pytest.fixture
def mock_sio():
    """Create a mock socket.io server"""
    mock = MagicMock()
    mock.enter_room = AsyncMock()
    mock.emit = AsyncMock()
    mock.save_session = AsyncMock()
    mock.get_environ = MagicMock()
    mock.get_session = AsyncMock()
    mock.leave_room = AsyncMock()
    return mock

@pytest.mark.asyncio
async def test_widget_connect(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch):
    """Test widget connection handler"""
    from app.api import widget_chat
    
    # Mock dependencies
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    
    # Mock authentication
    conversation_token = "test_token"
    mock_auth_result = (
        str(test_widget.id),
        str(test_widget.organization_id),
        str(test_customer.id),
        conversation_token
    )
    monkeypatch.setattr(
        widget_chat,
        "authenticate_socket_conversation_token",
        AsyncMock(return_value=mock_auth_result)
    )
    _accept_conversation_token(monkeypatch)
    
    # Mock WidgetRepository.get_widget to return our test widget
    monkeypatch.setattr(
        "app.repositories.widget.WidgetRepository.get_widget",
        lambda self, widget_id: test_widget
    )
    
    # Mock AIConfigRepository
    mock_ai_config_repo = MagicMock()
    mock_ai_config_repo.get_active_config.return_value = test_ai_config
    monkeypatch.setattr(widget_chat, "AIConfigRepository", lambda db: mock_ai_config_repo)
    
    # No conversation to resume
    monkeypatch.setattr(
        "app.repositories.session_to_agent.SessionToAgentRepository.get_active_widget_session",
        lambda self, customer_id, agent_id, scope: None
    )
    
    # Mock create_session to handle UUID conversion
    def mock_create_session(self, session_id, agent_id, customer_id, organization_id, **kwargs):
        session = SessionToAgent(
            session_id=session_id if isinstance(session_id, UUID) else UUID(session_id),
            agent_id=agent_id if isinstance(agent_id, UUID) else UUID(str(agent_id)),
            customer_id=customer_id if isinstance(customer_id, UUID) else UUID(str(customer_id)),
            organization_id=organization_id if isinstance(organization_id, UUID) else UUID(str(organization_id)),
            status=SessionStatus.OPEN
        )
        self.db.add(session)
        self.db.commit()
        return session
    
    monkeypatch.setattr(
        "app.repositories.session_to_agent.SessionToAgentRepository.create_session",
        mock_create_session
    )
    
    # Test connection
    sid = "test_sid"
    environ = {}
    # The browser's languages, kept in order for what draws the reply
    auth = {"languages": ["xx-YY", "fr-CA", "en"]}
    
    result = await widget_chat.widget_connect(sid, environ, auth)
    
    assert result is True
    # The conversation's room, and the agent's for Online/Offline changes
    rooms = [call.args[1] for call in mock_sio.enter_room.call_args_list]
    assert rooms[1:] == [f"agent_presence_{test_widget.agent_id}"]
    mock_sio.save_session.assert_called_once()
    # The header's presence as of now, not as of the page load
    assert call('presence', {'mode': 'ai', 'available': True}, to=sid, namespace='/widget') \
        in mock_sio.emit.call_args_list
    
    # Verify session data was saved
    session_data = mock_sio.save_session.call_args[0][1]
    assert session_data["languages"] == ["xx-YY", "fr-CA", "en"]
    assert session_data["widget_id"] == str(test_widget.id)
    assert session_data["org_id"] == str(test_widget.organization_id)
    assert session_data["agent_id"] == str(test_widget.agent_id)
    assert session_data["customer_id"] == str(test_customer.id)
    assert "session_id" in session_data
    # ai_config is stored as a plain snapshot (not the live ORM object) so it survives
    # after this handler's db session closes - see widget_chat.py's widget_connect.
    assert session_data["ai_config"].encrypted_api_key == test_ai_config.encrypted_api_key
    assert session_data["ai_config"].model_name == test_ai_config.model_name
    assert session_data["ai_config"].model_type == test_ai_config.model_type
    assert session_data["conversation_token"] == conversation_token

@pytest.mark.asyncio
async def test_widget_chat_message(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch):
    """Test widget chat message handler"""
    from app.api import widget_chat
    from app.services import message_delivery
    
    # Mock dependencies
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    
    # Create a test session
    session_id = uuid4()
    
    # Mock authentication
    conversation_token = "test_token"
    mock_auth_result = (str(test_widget.id), str(test_widget.organization_id), str(test_customer.id), conversation_token)
    monkeypatch.setattr(
        widget_chat,
        "authenticate_socket_conversation_token",
        AsyncMock(return_value=mock_auth_result)
    )
    
    # Create a test session
    from app.repositories.session_to_agent import SessionToAgentRepository
    session_repo = SessionToAgentRepository(db)
    session_repo.create_session(
        session_id=session_id,
        agent_id=test_widget.agent_id,
        customer_id=test_customer.id,
        organization_id=test_widget.organization_id
    )
    
    # Mock session data
    mock_sio.get_session.return_value = {
        "widget_id": str(test_widget.id),
        "org_id": str(test_widget.organization_id),
        "agent_id": str(test_widget.agent_id),
        "customer_id": str(test_customer.id),
        "session_id": str(session_id),
        "ai_config": test_ai_config,
        "conversation_token": conversation_token
    }
    
    # Mock get_environ to return empty dict
    mock_sio.get_environ.return_value = {}
    
    # The conversation this socket connected to
    mock_session = MagicMock()
    mock_session.session_id = session_id
    mock_session.status = SessionStatus.OPEN
    mock_session.user_id = None
    mock_session.workflow_id = None  # Explicitly set to None to avoid workflow path
    mock_session.agent_id = test_widget.agent_id
    monkeypatch.setattr(
        widget_chat,
        "_own_session",
        lambda session_repo, session, active_only=True: mock_session
    )
    
    # Test chat message
    sid = "test_sid"
    data = {
        "message": "Hello, how can I help you?"
    }
    
    # Mock ChatAgent
    mock_chat_agent = MagicMock()
    held = []

    async def reply(*args, **kwargs):
        # Whether the handler's session sat on a connection through the model call
        held.append(db.in_transaction())
        return MagicMock(
            message="I'm here to help!",
            transfer_to_human=False,
            shopify_output=MagicMock(model_dump=MagicMock(return_value={}))
        )
    mock_chat_agent.get_response = AsyncMock(side_effect=reply)
    mock_chat_agent.agent.session_id = session_id
    mock_chat_agent.safe_cleanup_mcp_tools = AsyncMock()

    # Mock workflow execution to avoid database errors
    mock_workflow_execution = MagicMock()
    mock_result = MagicMock()
    mock_result.success = True
    mock_result.message = "I'm here to help!"
    mock_result.transfer_to_human = False
    mock_result.end_chat = False
    mock_result.form_data = None  # Set form_data to None to avoid display_form event
    mock_result.should_continue = True
    mock_workflow_execution.execute_workflow = AsyncMock(return_value=mock_result)
    
    with patch("app.services.widget_reply.ChatAgent.create_async", AsyncMock(return_value=mock_chat_agent)), \
         patch("app.api.widget_chat.WorkflowExecutionService", return_value=mock_workflow_execution):
        await widget_chat.handle_widget_chat(sid, data)
    
    # Get the actual call
    assert mock_sio.emit.called, "Socket emit was not called"
    call_args = mock_sio.emit.call_args
    
    # Verify event name
    assert call_args[0][0] == 'chat_response', f"Expected 'chat_response' event but got {call_args[0][0]}"
    
    # Verify data fields
    data = call_args[0][1]
    assert data['message'] == "I'm here to help!", f"Expected message 'I'm here to help!' but got {data['message']}"
    assert data['type'] == 'chat_response', f"Expected type 'chat_response' but got {data['type']}"
    assert data['transfer_to_human'] is False, f"Expected transfer_to_human=False but got {data['transfer_to_human']}"
    assert 'shopify_output' in data, "Missing shopify_output in response data"
    
    # Verify room and namespace
    kwargs = call_args[1]
    assert kwargs['room'] == str(session_id), f"Expected room={session_id} but got {kwargs['room']}"
    assert kwargs['namespace'] == '/widget', f"Expected namespace='/widget' but got {kwargs['namespace']}"

    # The indicator is server-driven: it must be switched on before the reply,
    # and the reply is what switches it off client-side.
    emitted = [c[0][0] for c in mock_sio.emit.call_args_list]
    assert 'bot_typing' in emitted
    assert emitted.index('bot_typing') < emitted.index('chat_response')

    # A few concurrent chats would otherwise use up the connection pool
    assert held == [False]

def _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch,
                      status=SessionStatus.OPEN):
    """A widget socket in an open conversation nobody holds. Returns its session id."""
    from app.api import widget_chat
    from app.services import message_delivery

    monkeypatch.setattr(widget_chat, "sio", mock_sio)

    monkeypatch.setattr(widget_reply, "sio", mock_sio)

    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)

    session_id = uuid4()
    conversation_token = "test_token"
    monkeypatch.setattr(
        widget_chat,
        "authenticate_socket_conversation_token",
        AsyncMock(return_value=(str(test_widget.id), str(test_widget.organization_id),
                                str(test_customer.id), conversation_token))
    )

    from app.repositories.session_to_agent import SessionToAgentRepository
    SessionToAgentRepository(db).create_session(
        session_id=session_id,
        agent_id=test_widget.agent_id,
        customer_id=test_customer.id,
        organization_id=test_widget.organization_id
    )

    mock_sio.get_session.return_value = {
        "widget_id": str(test_widget.id),
        "org_id": str(test_widget.organization_id),
        "agent_id": str(test_widget.agent_id),
        "customer_id": str(test_customer.id),
        "session_id": str(session_id),
        "ai_config": test_ai_config,
        "conversation_token": conversation_token,
    }
    mock_sio.get_environ.return_value = {}

    mock_session = MagicMock()
    mock_session.session_id = session_id
    mock_session.status = status
    mock_session.user_id = None
    mock_session.group_id = None
    mock_session.workflow_id = None
    mock_session.channel = 'web'
    mock_session.agent_id = test_widget.agent_id
    mock_session.organization_id = test_widget.organization_id
    mock_session.customer_id = test_customer.id
    monkeypatch.setattr(
        widget_chat,
        "_own_session",
        lambda session_repo, session, active_only=True: mock_session
    )

    return session_id


@pytest.mark.asyncio
@pytest.mark.parametrize("switched_off, reply", [
    ("ai_replies_enabled", HUMAN_ONLY_ACK),
    ("is_active", DEFAULT_OFFLINE_MESSAGE),
])
async def test_human_only_agent_waits_instead_of_answering(
    db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch, switched_off, reply
):
    """AI replies off, or the agent set Offline: no model, and no transfer
    flow either.

    The chat was never with the AI, so there is nothing to hand over. It just
    waits in the inbox — no "I'm transferring you" line and no handoff contact
    form. notify_new_chat has already told the team it is there.
    """
    from app.api import widget_chat
    from app.models.agent import Agent

    agent = db.query(Agent).filter(Agent.id == test_widget.agent_id).one()
    setattr(agent, switched_off, False)
    db.commit()
    session_id = _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch)

    with patch("app.services.widget_reply.ChatAgent.create_async", AsyncMock()) as create_async, \
         patch("app.api.widget_chat.get_agent_availability_response", AsyncMock()) as availability:
        await widget_chat.handle_widget_chat("test_sid", {"message": "hello"})
        create_async.assert_not_awaited()
        # No transfer flow: this is what produced the "transferring you to a
        # qualified agent" line and the contact form.
        availability.assert_not_awaited()

    # Still a plain open chat nobody has picked up — not "transferred".
    stored = SessionToAgentRepository(db).get_session(str(session_id))
    assert stored.status == SessionStatus.OPEN
    assert stored.user_id is None

    # Their message reaches the dashboard so someone can pick it up...
    events = [c[0][0] for c in mock_sio.emit.call_args_list]
    assert 'chat_reply' in events

    # ...and the typing indicator is never started, because nothing is being
    # produced. This is what left the dots spinning on every message.
    assert 'bot_typing' not in events

    # ...and they get one plain acknowledgement rather than an endless typing
    # indicator over an empty thread.
    messages = await ChatRepository(db).get_session_history(str(session_id))
    assert [m.message_type for m in messages] == ['user', 'bot']
    assert messages[1].message == reply


@pytest.mark.asyncio
async def test_switching_offline_mid_chat_tells_the_visitor_once(
    db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch
):
    """An open chat already under way gets the offline message on the visitor's
    next message after the switch — before, it got nothing — and only once."""
    from app.api import widget_chat
    from app.models.agent import Agent

    session_id = _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch)
    ChatRepository(db).create_message({
        "message": "earlier", "message_type": "user", "session_id": str(session_id),
        "organization_id": str(test_widget.organization_id), "customer_id": str(test_customer.id),
    })
    agent = db.query(Agent).filter(Agent.id == test_widget.agent_id).one()
    agent.is_active = False
    db.commit()

    await widget_chat.handle_widget_chat("test_sid", {"message": "anyone there?"})
    await widget_chat.handle_widget_chat("test_sid", {"message": "hello?"})

    bot = [m.message for m in await ChatRepository(db).get_session_history(str(session_id))
           if m.message_type == 'bot']
    assert bot == [DEFAULT_OFFLINE_MESSAGE]


@pytest.mark.asyncio
@pytest.mark.parametrize("ask_email", [True, False])
async def test_the_offline_message_asks_for_an_email_when_the_agent_does(
    db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch, ask_email
):
    """With its switch on, the offline message is followed by the email-only
    contact form (which asks only if we have no email); off, nothing follows."""
    from app.api import widget_chat
    from app.models.agent import Agent

    agent = db.query(Agent).filter(Agent.id == test_widget.agent_id).one()
    agent.is_active = False
    agent.offline_ask_email = ask_email
    db.commit()
    _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch)

    with patch("app.api.widget_chat.send_handoff_contact_form", AsyncMock()) as form:
        await widget_chat.handle_widget_chat("test_sid", {"message": "hello"})
        await widget_chat.handle_widget_chat("test_sid", {"message": "hello?"})
    if ask_email:
        form.assert_awaited_once()
        assert form.await_args.kwargs == {"offline": True}
    else:
        form.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_offline_agents_queued_chat_gets_the_offline_message_not_the_ai(
    db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch
):
    """A chat already queued for the team when the agent goes Offline: the
    visitor is told it is offline, and no model writes an availability line."""
    from app.api import widget_chat
    from app.models.agent import Agent

    agent = db.query(Agent).filter(Agent.id == test_widget.agent_id).one()
    agent.is_active = False
    db.commit()
    session_id = _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch,
                                   status=SessionStatus.TRANSFERRED)

    with patch("app.api.widget_chat.get_agent_availability_response", AsyncMock()) as availability:
        await widget_chat.handle_widget_chat("test_sid", {"message": "hello"})
        availability.assert_not_awaited()

    bot = [m.message for m in await ChatRepository(db).get_session_history(str(session_id))
           if m.message_type == 'bot']
    assert bot == [DEFAULT_OFFLINE_MESSAGE]


@pytest.mark.asyncio
async def test_widget_chat_history(db, test_widget, test_customer, mock_sio, monkeypatch):
    """Test widget chat history handler"""
    from app.api import widget_chat
    from app.services import message_delivery
    
    # Mock dependencies
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    
    # Create a test session
    session_id = uuid4()
    
    # Mock authentication
    conversation_token = "test_token"
    mock_auth_result = (str(test_widget.id), str(test_widget.organization_id), str(test_customer.id), conversation_token)
    monkeypatch.setattr(
        widget_chat,
        "authenticate_socket_conversation_token",
        AsyncMock(return_value=mock_auth_result)
    )
    
    # Create a test session
    from app.repositories.session_to_agent import SessionToAgentRepository
    session_repo = SessionToAgentRepository(db)
    session_repo.create_session(
        session_id=session_id,
        agent_id=test_widget.agent_id,
        customer_id=test_customer.id,
        organization_id=test_widget.organization_id
    )
    
    # Mock session data that matches authentication
    mock_sio.get_session.return_value = {
        "widget_id": str(test_widget.id),
        "org_id": str(test_widget.organization_id),
        "agent_id": str(test_widget.agent_id),
        "customer_id": str(test_customer.id),
        "session_id": str(session_id),
        "conversation_token": conversation_token
    }
    
    # Mock get_environ to return empty dict
    mock_sio.get_environ.return_value = {}
    
    # Test get chat history
    sid = "test_sid"
    
    await widget_chat.get_widget_chat_history(sid)
    
    # Verify chat history was emitted
    mock_sio.emit.assert_called_with(
        'chat_history',
        {
            'messages': [],
            'type': 'chat_history'
        },
        to=sid,
        namespace='/widget'
    )

@pytest.mark.asyncio
async def test_agent_connect(db, mock_sio, monkeypatch):
    """Test agent connection handler"""
    from app.api import widget_chat
    
    # Mock dependencies
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    
    # Mock authentication
    user_id = uuid4()
    org_id = uuid4()
    mock_auth_result = ("test_token", str(user_id), str(org_id))
    monkeypatch.setattr(
        widget_chat,
        "authenticate_socket",
        AsyncMock(return_value=mock_auth_result)
    )
    
    # Test connection
    sid = "test_sid"
    environ = {}
    auth = {}
    
    result = await widget_chat.agent_connect(sid, environ, auth)
    
    assert result is True
    mock_sio.save_session.assert_called_once()
    
    # Verify session data was saved
    session_data = mock_sio.save_session.call_args[0][1]
    assert session_data["user_id"] == str(user_id)
    assert session_data["organization_id"] == str(org_id)

@pytest.mark.asyncio
async def test_agent_message(db, test_widget, test_customer, test_user, mock_sio, monkeypatch):
    """A reply over the socket (dashboards before the REST send) is stored and
    reaches the widget."""
    from app.api import widget_chat
    from app.models.chat_history import ChatHistory
    from app.services import message_delivery

    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)

    session_id = uuid4()
    from app.repositories.session_to_agent import SessionToAgentRepository
    SessionToAgentRepository(db).create_session(
        session_id=session_id, agent_id=test_widget.agent_id, customer_id=test_customer.id,
        user_id=test_user.id, organization_id=test_widget.organization_id)
    mock_sio.get_session.return_value = {
        "user_id": str(test_user.id), "organization_id": str(test_widget.organization_id)}

    await widget_chat.handle_agent_message("test_sid", {
        "message": "How can I help you?", "session_id": str(session_id)})

    stored = db.query(ChatHistory).filter_by(session_id=session_id, message_type="agent").one()
    assert stored.message == "How can I help you?"
    assert stored.user_id == test_user.id
    responses = [c for c in mock_sio.emit.call_args_list if c.args[0] == 'chat_response']
    assert len(responses) == 1
    message_data = responses[0].args[1]
    assert message_data['message'] == "How can I help you?"
    assert message_data['message_id'] == stored.id
    assert message_data['type'] == 'agent_message'
    assert message_data['message_type'] == 'agent'
    assert message_data['end_chat'] is False
    assert responses[0].kwargs['room'] == str(session_id)
    assert responses[0].kwargs['namespace'] == '/widget'
    assert not [c for c in mock_sio.emit.call_args_list if c.args[0] == 'error']


@pytest.mark.asyncio
async def test_agent_message_sent_twice_is_stored_and_sent_once(db, test_widget, test_customer, test_user,
                                                                mock_sio, monkeypatch):
    """socket.io holds emits while it reconnects and sends them after: a reply
    the dashboard also sent again under the same client_id goes out once."""
    from app.api import widget_chat
    from app.models.chat_history import ChatHistory
    from app.services import message_delivery

    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    session_id = uuid4()
    from app.repositories.session_to_agent import SessionToAgentRepository
    SessionToAgentRepository(db).create_session(
        session_id=session_id, agent_id=test_widget.agent_id, customer_id=test_customer.id,
        user_id=test_user.id, organization_id=test_widget.organization_id)
    mock_sio.get_session.return_value = {
        "user_id": str(test_user.id), "organization_id": str(test_widget.organization_id)}
    data = {"message": "On it", "session_id": str(session_id), "client_id": "c-twice"}

    await widget_chat.handle_agent_message("test_sid", data)
    await widget_chat.handle_agent_message("test_sid", data)

    stored = db.query(ChatHistory).filter_by(session_id=session_id, message_type="agent").one()
    assert len([c for c in mock_sio.emit.call_args_list if c.args[0] == 'chat_response']) == 1
    acks = [c.args[1] for c in mock_sio.emit.call_args_list if c.args[0] == 'agent_message_stored']
    assert acks == [{"session_id": str(session_id), "client_id": "c-twice", "message_id": stored.id}] * 2


# Additional comprehensive test cases for better coverage

class TestUtilityFunctions:
    """Test utility functions in widget_chat module"""
    
    def test_format_datetime(self):
        """Test format_datetime function"""
        from app.api.widget_chat import format_datetime
        
        # Test with datetime
        dt = datetime.datetime(2024, 1, 1, 12, 0, 0)
        result = format_datetime(dt)
        assert result == "2024-01-01T12:00:00"
        
        # Test with None
        result = format_datetime(None)
        assert result is None
    
    def test_validate_email(self):
        """Test validate_email function"""
        from app.api.widget_chat import validate_email
        
        # Valid emails
        assert validate_email("test@example.com") is True
        assert validate_email("user.name@domain.co.uk") is True
        
        # Invalid emails
        assert validate_email("invalid-email") is False
        assert validate_email("@domain.com") is False
        assert validate_email("user@") is False
        assert validate_email("") is False
        assert validate_email(None) is False
    
    def test_validate_phone_number(self):
        """Test validate_phone_number function"""
        from app.api.widget_chat import validate_phone_number
        
        # Valid phone numbers
        assert validate_phone_number("1234567") is True
        assert validate_phone_number("+1-234-567-8901") is True
        assert validate_phone_number("(555) 123-4567") is True
        
        # Invalid phone numbers
        assert validate_phone_number("123456") is False  # Too short
        assert validate_phone_number("1234567890123456") is False  # Too long
        assert validate_phone_number("") is False
        assert validate_phone_number(None) is False
    
    def test_validate_form_field(self):
        """Test validate_form_field function"""
        from app.api.widget_chat import validate_form_field
        
        # Required field validation
        field_config = {"name": "email", "label": "Email", "type": "email", "required": True}
        assert validate_form_field(field_config, "") == "Email is required"
        assert validate_form_field(field_config, None) == "Email is required"
        
        # Email validation
        assert validate_form_field(field_config, "invalid-email") == "Please enter a valid email address for Email"
        assert validate_form_field(field_config, "test@example.com") is None
        
        # Phone validation
        phone_config = {"name": "phone", "label": "Phone", "type": "tel", "required": True}
        assert validate_form_field(phone_config, "123") == "Please enter a valid phone number for Phone"
        assert validate_form_field(phone_config, "1234567890") is None
        
        # Text length validation
        text_config = {"name": "name", "label": "Name", "type": "text", "minLength": 2, "maxLength": 10}
        assert validate_form_field(text_config, "A") == "Name must be at least 2 characters"
        assert validate_form_field(text_config, "A" * 11) == "Name must not exceed 10 characters"
        assert validate_form_field(text_config, "John") is None
        
        # Number validation
        number_config = {"name": "age", "label": "Age", "type": "number", "minLength": 18, "maxLength": 100}
        assert validate_form_field(number_config, "17") == "Age must be at least 18"
        assert validate_form_field(number_config, "101") == "Age must not exceed 100"
        assert validate_form_field(number_config, "invalid") == "Age must be a valid number"
        assert validate_form_field(number_config, "25") is None
    
    def test_validate_form_data(self):
        """Test validate_form_data function"""
        from app.api.widget_chat import validate_form_data
        
        form_fields = [
            {"name": "email", "label": "Email", "type": "email", "required": True},
            {"name": "name", "label": "Name", "type": "text", "required": True, "minLength": 2}
        ]
        
        # Valid data
        form_data = {"email": "test@example.com", "name": "John"}
        errors = validate_form_data(form_fields, form_data)
        assert errors == []
        
        # Invalid data
        form_data = {"email": "invalid", "name": "A"}
        errors = validate_form_data(form_fields, form_data)
        assert len(errors) == 2
        assert "Please enter a valid email address for Email" in errors
        assert "Name must be at least 2 characters" in errors


class TestWidgetConnectionErrors:
    """Test widget connection error scenarios"""
    
    @staticmethod
    def _signed_token(widget_id, expires_in):
        """A conversation token of ours, signed like the real ones."""
        from jose import jwt
        from app.core.security import ALGORITHM, CONVERSATION_SECRET_KEY
        exp = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=expires_in)
        return jwt.encode({"widget_id": str(widget_id), "type": "conversation", "jti": str(uuid4()),
                           "sub": str(uuid4()), "exp": exp}, CONVERSATION_SECRET_KEY, algorithm=ALGORITHM)

    @pytest.mark.asyncio
    async def test_widget_connect_with_expired_token_is_refused_for_reauthorization(self, test_widget, mock_sio, monkeypatch):
        """A token that lapsed in an open tab is refused with a reason the widget
        acts on (it authorizes again), not as a failure it retries forever."""
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        token = self._signed_token(test_widget.id, expires_in=-60)

        with pytest.raises(SocketRefused) as refused:
            await widget_chat.widget_connect("test_sid", {}, {"conversation_token": token, "widget_id": str(test_widget.id)})

        assert refused.value.error_args['data'] == {
            'error': 'Conversation token no longer valid', 'type': 'token_invalid'}
        mock_sio.emit.assert_not_called()

    @pytest.mark.asyncio
    async def test_widget_connect_with_revoked_token_is_refused_for_reauthorization(self, test_widget, mock_sio, monkeypatch):
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        monkeypatch.setattr("app.core.security._is_token_in_redis", lambda jti: False)
        monkeypatch.setattr("app.services.conversation_token._is_token_in_redis", lambda jti: False)
        token = self._signed_token(test_widget.id, expires_in=3600)

        with pytest.raises(SocketRefused) as refused:
            await widget_chat.widget_connect("test_sid", {}, {"conversation_token": token})

        assert refused.value.error_args['data']['type'] == 'token_invalid'

    @pytest.mark.asyncio
    async def test_widget_connect_token_lapsing_mid_connect_is_refused_for_reauthorization(
            self, test_widget, test_customer, mock_sio, monkeypatch):
        """The token verified a moment ago and no longer does by the scope check."""
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(str(test_widget.id), str(test_widget.organization_id), str(test_customer.id), "token"))
        )
        monkeypatch.setattr(widget_chat, "verify_conversation_token", lambda token: None)

        with pytest.raises(SocketRefused) as refused:
            await widget_chat.widget_connect("test_sid", {}, {"conversation_token": "token"})

        assert refused.value.error_args['data']['type'] == 'token_invalid'

    @pytest.mark.asyncio
    async def test_widget_connect_without_token_still_fails_as_before(self, mock_sio, monkeypatch):
        """No token is nothing authorizing again can be told about from here."""
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)

        result = await widget_chat.widget_connect("test_sid", {}, {"widget_id": "w"})

        assert result is False
        mock_sio.emit.assert_called_with(
            'error', {'error': 'Connection failed', 'type': 'connection_error'},
            to="test_sid", namespace='/widget')

    @pytest.mark.asyncio
    async def test_widget_connect_authentication_failed(self, mock_sio, monkeypatch):
        """Test widget connection with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(side_effect=ValueError("Authentication failed"))
        )
        
        result = await widget_chat.widget_connect("test_sid", {}, {})
        
        assert result is False
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Connection failed', 'type': 'connection_error'},
            to="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_widget_connect_no_ai_config(self, db, test_widget, test_customer, mock_sio, monkeypatch):
        """Test widget connection when no AI config is available"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        
        # Mock authentication
        mock_auth_result = (
            str(test_widget.id),
            str(test_widget.organization_id),
            str(test_customer.id),
            "test_token"
        )
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=mock_auth_result)
        )
        _accept_conversation_token(monkeypatch)
        
        # Mock WidgetRepository
        monkeypatch.setattr(
            "app.repositories.widget.WidgetRepository.get_widget",
            lambda self, widget_id: test_widget
        )
        
        # Mock AIConfigRepository to return None
        mock_ai_config_repo = MagicMock()
        mock_ai_config_repo.get_active_config.return_value = None
        monkeypatch.setattr(widget_chat, "AIConfigRepository", lambda db: mock_ai_config_repo)
        
        # The reason travels in the refusal: browsers drop events emitted to a
        # connection that is then refused.
        with pytest.raises(SocketRefused) as refused:
            await widget_chat.widget_connect("test_sid", {}, {})

        assert refused.value.error_args['data'] == {
            'error': 'AI configuration required', 'type': 'ai_config_missing'}
        mock_sio.emit.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("customer_id", [None, "None"])
    async def test_widget_connect_without_customer_is_refused(self, db, test_widget, test_ai_config, mock_sio, monkeypatch, customer_id):
        """The widget page's anonymous token (no `sub`) is refused before any
        session insert - it used to hit the NOT NULL customer_id constraint."""
        from app.api import widget_chat

        monkeypatch.setattr(widget_chat, "sio", mock_sio)

        monkeypatch.setattr(widget_reply, "sio", mock_sio)

        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(str(test_widget.id), str(test_widget.organization_id), customer_id, "anon_token"))
        )
        sessions_before = db.query(SessionToAgent).count()

        with pytest.raises(SocketRefused) as refused:
            await widget_chat.widget_connect("test_sid", {}, {})

        assert refused.value.error_args['data'] == {
            'error': 'Visitor not authorized yet', 'type': 'customer_required'}
        assert db.query(SessionToAgent).count() == sessions_before
        mock_sio.save_session.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_widget_connect_invalid_widget(self, db, mock_sio, monkeypatch):
        """Test widget connection with invalid widget ID"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        
        # Mock authentication
        mock_auth_result = ("invalid_widget_id", "org_id", "customer_id", "test_token")
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=mock_auth_result)
        )
        _accept_conversation_token(monkeypatch)
        
        # Mock WidgetRepository to return None
        monkeypatch.setattr(
            "app.repositories.widget.WidgetRepository.get_widget",
            lambda self, widget_id: None
        )
        
        result = await widget_chat.widget_connect("test_sid", {}, {})
        
        assert result is False


class TestWidgetChatErrors:
    """Test widget chat error scenarios"""
    
    @pytest.mark.asyncio
    async def test_handle_widget_chat_authentication_failed(self, mock_sio, monkeypatch):
        """Test chat handler with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        await widget_chat.handle_widget_chat("test_sid", {"message": "Hello"})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_handle_widget_chat_empty_message(self, mock_sio, monkeypatch):
        """Test chat handler with empty message"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {
            "session_id": "test_session",
            "widget_id": "widget_id",
            "org_id": "org_id",
            "customer_id": "customer_id"
        }
        
        # Mock authentication
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=("widget_id", "org_id", "customer_id", "token"))
        )
        
        # Should return early without processing
        await widget_chat.handle_widget_chat("test_sid", {"message": ""})
        
        # Should not emit any error or response
        mock_sio.emit.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_handle_widget_chat_session_mismatch(self, mock_sio, monkeypatch):
        """Test chat handler with session mismatch"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data with different IDs
        mock_sio.get_session.return_value = {
            "session_id": "test_session",
            "widget_id": "different_widget_id",
            "org_id": "different_org_id",
            "customer_id": "different_customer_id"
        }
        
        # Mock authentication with different IDs
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=("widget_id", "org_id", "customer_id", "token"))
        )
        
        await widget_chat.handle_widget_chat("test_sid", {"message": "Hello"})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Unable to process your request, please try again later.', 'type': 'chat_error'},
            to="test_sid",
            namespace='/widget'
        )


class TestChatHistoryErrors:
    """Test chat history error scenarios"""
    
    @pytest.mark.asyncio
    async def test_get_chat_history_authentication_failed(self, mock_sio, monkeypatch):
        """Test chat history with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        await widget_chat.get_widget_chat_history("test_sid")
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_live_connection_does_not_recheck_the_token(self, mock_sio, monkeypatch):
        """The token authenticates the connection, not every event on it.

        Re-verifying it per event tore working chats down the moment the token's
        TTL passed, or Redis lost its JTI (#315). An established socket carries
        its identity in the server-side session.
        """
        from app.api import widget_chat

        monkeypatch.setattr(widget_chat, "sio", mock_sio)

        monkeypatch.setattr(widget_reply, "sio", mock_sio)

        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)

        mock_sio.get_session.return_value = {
            "widget_id": "widget_id",
            "org_id": "org_id",
            "customer_id": "customer_id",
            "agent_id": "agent_id",
            "conversation_token": "expired-token",
        }

        # Would reject the token if anything still asked it to.
        reauth = AsyncMock(return_value=(None, None, None, None))
        monkeypatch.setattr(widget_chat, "authenticate_socket_conversation_token", reauth)

        await widget_chat.get_widget_chat_history("test_sid")

        reauth.assert_not_called()
        auth_errors = [
            call for call in mock_sio.emit.call_args_list
            if call.args and call.args[0] == 'error'
            and call.args[1].get('type') == 'auth_error'
        ]
        assert auth_errors == []


class TestAgentHandlers:
    """Test agent-related handlers"""
    
    @pytest.mark.asyncio
    async def test_agent_connect_authentication_failed(self, mock_sio, monkeypatch):
        """Test agent connection with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket",
            AsyncMock(side_effect=ValueError("Authentication failed"))
        )
        
        result = await widget_chat.agent_connect("test_sid", {}, {})
        
        assert result is False
    
    @pytest.mark.asyncio
    async def test_handle_join_room_no_session_id(self, mock_sio, monkeypatch):
        """Test join room handler without session ID"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"user_id": "test_user"}
        
        await widget_chat.handle_join_room("test_sid", {})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Failed to join room', 'type': 'room_error'},
            to="test_sid",
            namespace='/agent'
        )
    
    @pytest.mark.asyncio
    async def test_handle_join_room_valid_session(self, db, test_widget, test_customer, test_user, mock_sio, monkeypatch):
        """Test join room handler for valid session"""
        from app.api import widget_chat
        from app.repositories.session_to_agent import SessionToAgentRepository
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        
        # Create a test session
        session_id = uuid4()
        session_repo = SessionToAgentRepository(db)
        session_repo.create_session(
            session_id=session_id,
            agent_id=test_widget.agent_id,
            customer_id=test_customer.id,
            user_id=test_user.id,
            organization_id=test_widget.organization_id
        )
        
        # Mock session data
        mock_sio.get_session.return_value = {"user_id": str(test_user.id)}
        
        await widget_chat.handle_join_room("test_sid", {"session_id": str(session_id)})
        
        mock_sio.enter_room.assert_called_with("test_sid", str(session_id), namespace='/agent')
    
    @pytest.mark.asyncio
    async def test_handle_join_room_unauthorized_user_room(self, mock_sio, monkeypatch):
        """Test join room handler for unauthorized user room"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data with different user ID
        mock_sio.get_session.return_value = {"user_id": "different_user"}
        
        await widget_chat.handle_join_room("test_sid", {"session_id": "user_test_user"})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Failed to join room', 'type': 'room_error'},
            to="test_sid",
            namespace='/agent'
        )
    
    @pytest.mark.asyncio
    async def test_handle_leave_room_no_session(self, mock_sio, monkeypatch):
        """Test leave room handler without session"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock no session
        mock_sio.get_session.return_value = None
        
        await widget_chat.handle_leave_room("test_sid", {"session_id": "test_session"})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Failed to leave room', 'type': 'room_error'},
            to="test_sid",
            namespace='/agent'
        )
    
    @pytest.mark.asyncio
    async def test_handle_leave_room_no_session_id(self, mock_sio, monkeypatch):
        """Test leave room handler without session ID"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"user_id": "test_user"}
        
        await widget_chat.handle_leave_room("test_sid", {})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Failed to leave room', 'type': 'room_error'},
            to="test_sid",
            namespace='/agent'
        )
    
    @pytest.mark.asyncio
    async def test_handle_leave_room_success(self, mock_sio, monkeypatch):
        """Test successful leave room"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"user_id": "test_user"}
        
        await widget_chat.handle_leave_room("test_sid", {"session_id": "test_session"})
        
        mock_sio.leave_room.assert_called_with("test_sid", "test_session", namespace='/agent')
        
        # Check for room event emission
        room_event_calls = [call for call in mock_sio.emit.call_args_list if call[0][0] == 'room_event']
        assert len(room_event_calls) > 0


class TestTakenOver:
    """Only the person a conversation is assigned to may announce a takeover,
    and the widget hears their own name and picture."""

    @pytest.fixture
    def takeover(self, db, mock_sio, monkeypatch, test_user, test_agent, test_customer, test_organization):
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        conversation = SessionToAgent(
            session_id=uuid4(), agent_id=test_agent.id, customer_id=test_customer.id,
            organization_id=test_organization.id, user_id=test_user.id, status=SessionStatus.OPEN)
        db.add(conversation)
        db.commit()
        mock_sio.get_session.return_value = {
            "user_id": str(test_user.id), "organization_id": str(test_organization.id)}
        return conversation

    @staticmethod
    def _widget_emits(mock_sio):
        return [c for c in mock_sio.emit.call_args_list if c.args[0] == 'handle_taken_over']

    @pytest.mark.asyncio
    async def test_the_assigned_agent_announces_with_their_own_record(self, takeover, mock_sio, test_user):
        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        mock_sio.emit.assert_called_once_with(
            'handle_taken_over',
            {'session_id': str(takeover.session_id), 'user_name': test_user.full_name, 'profile_picture': ''},
            room=str(takeover.session_id), namespace='/widget')

    @pytest.mark.asyncio
    async def test_a_spoofed_name_or_picture_is_ignored(self, takeover, mock_sio, test_user, db):
        test_user.profile_pic = "https://cdn.example.com/real.png"
        db.commit()

        await widget_chat.handle_taken_over("sid", {
            "session_id": str(takeover.session_id),
            "user_name": "Bank Security Team",
            "profile_picture": "https://attacker.example/x.png",
        })

        payload = self._widget_emits(mock_sio)[0].args[1]
        assert payload['user_name'] == test_user.full_name
        assert payload['profile_picture'] == "https://cdn.example.com/real.png"

    @pytest.mark.asyncio
    async def test_an_agent_of_another_org_is_refused(self, takeover, mock_sio, db, test_user):
        other_org = Organization(name="Other Org", domain="other.com", timezone="UTC")
        db.add(other_org)
        db.commit()
        outsider = User(id=uuid4(), organization_id=other_org.id, email="out@other.com",
                        full_name="Outsider", hashed_password="x", is_active=True)
        db.add(outsider)
        db.commit()
        mock_sio.get_session.return_value = {
            "user_id": str(outsider.id), "organization_id": str(other_org.id)}

        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        assert self._widget_emits(mock_sio) == []

    @pytest.mark.asyncio
    async def test_a_session_of_another_org_is_refused(self, takeover, mock_sio, db):
        """The assignee's socket says another org than the conversation's."""
        mock_sio.get_session.return_value = {
            **mock_sio.get_session.return_value, "organization_id": str(uuid4())}

        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        assert self._widget_emits(mock_sio) == []

    @pytest.mark.asyncio
    async def test_a_teammate_it_is_not_assigned_to_is_refused(self, takeover, mock_sio, db, test_organization):
        teammate = User(id=uuid4(), organization_id=test_organization.id, email="mate@test.com",
                        full_name="Teammate", hashed_password="x", is_active=True)
        db.add(teammate)
        db.commit()
        mock_sio.get_session.return_value = {
            "user_id": str(teammate.id), "organization_id": str(test_organization.id)}

        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        assert self._widget_emits(mock_sio) == []

    @pytest.mark.asyncio
    async def test_a_deactivated_assignee_is_refused(self, takeover, mock_sio, db, test_user):
        test_user.is_active = False
        db.commit()

        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        assert self._widget_emits(mock_sio) == []

    @pytest.mark.asyncio
    async def test_a_socket_without_a_session_is_refused(self, takeover, mock_sio):
        mock_sio.get_session.return_value = None

        await widget_chat.handle_taken_over("sid", {"session_id": str(takeover.session_id)})

        assert self._widget_emits(mock_sio) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("data", [{}, {"session_id": ""}, {"session_id": "not-a-uuid"},
                                      {"session_id": 42}, {"session_id": str(uuid4())}, None])
    async def test_a_missing_or_invalid_session_id_is_refused(self, takeover, mock_sio, data):
        await widget_chat.handle_taken_over("sid", data)

        assert self._widget_emits(mock_sio) == []


class TestRatingSubmission:
    """Test rating submission functionality"""
    
    @pytest.mark.asyncio
    async def test_handle_rating_submission_success(self, db, test_widget, test_customer, mock_sio, monkeypatch):
        """Test successful rating submission"""
        from app.api import widget_chat
        from app.repositories.session_to_agent import SessionToAgentRepository
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        
        # Create a test session
        session_id = uuid4()
        session_repo = SessionToAgentRepository(db)
        session_repo.create_session(
            session_id=session_id,
            agent_id=test_widget.agent_id,
            customer_id=test_customer.id,
            organization_id=test_widget.organization_id
        )
        
        # Mock session data
        mock_sio.get_session.return_value = {
            "session_id": str(session_id),
            "widget_id": str(test_widget.id),
            "org_id": str(test_widget.organization_id),
            "customer_id": str(test_customer.id)
        }
        
        # Mock authentication
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(
                str(test_widget.id),
                str(test_widget.organization_id),
                str(test_customer.id),
                "test_token"
            ))
        )
        
        # Mock the rating repository to avoid UUID issues
        mock_rating_repo = MagicMock()
        mock_rating_obj = MagicMock()
        mock_rating_repo.create_rating.return_value = mock_rating_obj
        monkeypatch.setattr(widget_chat, "RatingRepository", lambda db: mock_rating_repo)
        
        data = {"rating": 5, "feedback": "Great service!"}
        await widget_chat.handle_rating_submission("test_sid", data)
        
        # Check for success emission
        success_calls = [call for call in mock_sio.emit.call_args_list if call[0][0] == 'rating_submitted']
        assert len(success_calls) > 0
        assert success_calls[0][0][1]['success'] is True
    
    @pytest.mark.asyncio
    async def test_handle_rating_submission_bounds_feedback(
        self, db, test_widget, test_customer, mock_sio, monkeypatch
    ):
        """Feedback is anonymous visitor input that reaches the agent UI and
        the ticket activity feed — it must be capped and sanitized."""
        from app.api import widget_chat
        from app.repositories.session_to_agent import SessionToAgentRepository

        monkeypatch.setattr(widget_chat, "sio", mock_sio)

        monkeypatch.setattr(widget_reply, "sio", mock_sio)

        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)

        session_id = uuid4()
        SessionToAgentRepository(db).create_session(
            session_id=session_id,
            agent_id=test_widget.agent_id,
            customer_id=test_customer.id,
            organization_id=test_widget.organization_id
        )
        mock_sio.get_session.return_value = {
            "session_id": str(session_id),
            "widget_id": str(test_widget.id),
            "org_id": str(test_widget.organization_id),
            "customer_id": str(test_customer.id)
        }
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(
                str(test_widget.id),
                str(test_widget.organization_id),
                str(test_customer.id),
                "test_token"
            ))
        )
        mock_rating_repo = MagicMock()
        monkeypatch.setattr(widget_chat, "RatingRepository", lambda db: mock_rating_repo)

        await widget_chat.handle_rating_submission(
            "test_sid",
            {"rating": 4, "feedback": "x" * 5000 + "<script>alert(1)</script>"},
        )

        stored = mock_rating_repo.upsert_rating.call_args.kwargs["feedback"]
        assert len(stored) <= widget_chat.MAX_RATING_FEEDBACK_LENGTH
        assert "<script>" not in stored

    @pytest.mark.asyncio
    async def test_handle_rating_submission_rejects_non_string_feedback(
        self, mock_sio, monkeypatch
    ):
        """A non-string feedback payload must be refused, not persisted."""
        from app.api import widget_chat

        monkeypatch.setattr(widget_chat, "sio", mock_sio)

        monkeypatch.setattr(widget_reply, "sio", mock_sio)

        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        mock_sio.get_session.return_value = {
            "session_id": "test_session",
            "widget_id": "widget_id",
            "org_id": "org_id",
            "customer_id": "customer_id"
        }
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=("widget_id", "org_id", "customer_id", "token"))
        )

        await widget_chat.handle_rating_submission(
            "test_sid", {"rating": 5, "feedback": {"$ne": None}}
        )

        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Invalid feedback value', 'type': 'rating_error'},
            to="test_sid",
            namespace='/widget'
        )

    @pytest.mark.asyncio
    async def test_handle_rating_submission_invalid_rating(self, mock_sio, monkeypatch):
        """Test rating submission with invalid rating"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {
            "session_id": "test_session",
            "widget_id": "widget_id",
            "org_id": "org_id",
            "customer_id": "customer_id"
        }
        
        # Mock authentication
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=("widget_id", "org_id", "customer_id", "token"))
        )
        
        # Test invalid rating values
        invalid_ratings = [0, 6, -1, "invalid", None]
        
        for invalid_rating in invalid_ratings:
            mock_sio.reset_mock()
            data = {"rating": invalid_rating, "feedback": "Test feedback"}
            await widget_chat.handle_rating_submission("test_sid", data)
            
            mock_sio.emit.assert_called_with(
                'error',
                {'error': 'Invalid rating value', 'type': 'rating_error'},
                to="test_sid",
                namespace='/widget'
            )
    
    @pytest.mark.asyncio
    async def test_handle_rating_submission_authentication_failed(self, mock_sio, monkeypatch):
        """Test rating submission with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        data = {"rating": 5, "feedback": "Great service!"}
        await widget_chat.handle_rating_submission("test_sid", data)
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )


class TestWorkflowHandlers:
    """Test workflow-related handlers"""
    
    @pytest.mark.asyncio
    async def test_handle_get_workflow_state_authentication_failed(self, mock_sio, monkeypatch):
        """Test get workflow state with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        await widget_chat.handle_get_workflow_state("test_sid")
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_handle_proceed_workflow_authentication_failed(self, mock_sio, monkeypatch):
        """Test proceed workflow with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        await widget_chat.handle_proceed_workflow("test_sid", {})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_handle_form_submission_authentication_failed(self, mock_sio, monkeypatch):
        """Test form submission with authentication failure"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {"session_id": "test_session"}
        
        # Mock authentication failure
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=(None, None, None, None))
        )
        
        data = {"form_data": {"name": "John", "email": "john@example.com"}}
        await widget_chat.handle_form_submission("test_sid", data)
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'Authentication failed', 'type': 'auth_error'},
            room="test_sid",
            namespace='/widget'
        )
    
    @pytest.mark.asyncio
    async def test_handle_form_submission_no_form_data(self, mock_sio, monkeypatch):
        """Test form submission without form data"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        
        # Mock session data
        mock_sio.get_session.return_value = {
            "session_id": "test_session",
            "widget_id": "widget_id",
            "org_id": "org_id",
            "customer_id": "customer_id"
        }
        
        # Mock authentication
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=("widget_id", "org_id", "customer_id", "token"))
        )
        
        # Test with no form_data
        await widget_chat.handle_form_submission("test_sid", {})
        
        mock_sio.emit.assert_called_with(
            'error',
            {'error': 'No form data provided', 'type': 'form_error'},
            to="test_sid",
            namespace='/widget'
        )


class TestEnterpriseFeatures:
    """Test enterprise-specific features"""
    
    @pytest.mark.asyncio
    async def test_widget_connect_with_rate_limiting(self, db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch):
        """Test widget connection with rate limiting features"""
        from app.api import widget_chat
        
        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)
        
        # Mock authentication
        mock_auth_result = (
            str(test_widget.id),
            str(test_widget.organization_id),
            str(test_customer.id),
            "test_token"
        )
        monkeypatch.setattr(
            widget_chat,
            "authenticate_socket_conversation_token",
            AsyncMock(return_value=mock_auth_result)
        )
        _accept_conversation_token(monkeypatch)
        
        # Mock WidgetRepository
        monkeypatch.setattr(
            "app.repositories.widget.WidgetRepository.get_widget",
            lambda self, widget_id: test_widget
        )
        
        # Mock AIConfigRepository
        mock_ai_config_repo = MagicMock()
        mock_ai_config_repo.get_active_config.return_value = test_ai_config
        monkeypatch.setattr(widget_chat, "AIConfigRepository", lambda db: mock_ai_config_repo)
        
        # Mock other required components
        monkeypatch.setattr(
            "app.repositories.session_to_agent.SessionToAgentRepository.get_active_widget_session",
            lambda self, customer_id, agent_id, scope: None
        )
        
        def mock_create_session(self, session_id, agent_id, customer_id, organization_id, **kwargs):
            session = SessionToAgent(
                session_id=session_id if isinstance(session_id, UUID) else UUID(session_id),
                agent_id=agent_id if isinstance(agent_id, UUID) else UUID(str(agent_id)),
                customer_id=customer_id if isinstance(customer_id, UUID) else UUID(str(customer_id)),
                organization_id=organization_id if isinstance(organization_id, UUID) else UUID(str(organization_id)),
                status=SessionStatus.OPEN
            )
            self.db.add(session)
            self.db.commit()
            return session
        
        monkeypatch.setattr(
            "app.repositories.session_to_agent.SessionToAgentRepository.create_session",
            mock_create_session
        )
        
        result = await widget_chat.widget_connect("test_sid", {}, {})
        
        assert result is True
        
        # Verify session data includes rate limiting settings
        session_data = mock_sio.save_session.call_args[0][1]
        assert "enable_rate_limiting" in session_data
        assert "overall_limit_per_ip" in session_data
        assert "requests_per_sec" in session_data


class TestComplexScenarios:
    """Test complex scenarios and edge cases"""
    
    @pytest.mark.asyncio
    async def test_agent_message_with_end_chat(self, db, test_widget, test_customer, test_user, mock_sio, monkeypatch):
        """A dashboard from before POST /close still closes over the socket,
        through the same close: stored, announced, sent and acknowledged once."""
        from app.api import widget_chat
        from app.models.chat_history import ChatHistory
        from app.models.session_to_agent import SessionStatus
        from app.services import agent_close, message_delivery

        monkeypatch.setattr(widget_chat, "sio", mock_sio)
        monkeypatch.setattr(widget_reply, "sio", mock_sio)
        monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
        monkeypatch.setattr(message_delivery, "sio", mock_sio)
        serve_socket_db(monkeypatch, db)

        session_id = uuid4()
        from app.repositories.session_to_agent import SessionToAgentRepository
        SessionToAgentRepository(db).create_session(
            session_id=session_id, agent_id=test_widget.agent_id, customer_id=test_customer.id,
            user_id=test_user.id, organization_id=test_widget.organization_id)
        mock_sio.get_session.return_value = {
            "user_id": str(test_user.id), "organization_id": str(test_widget.organization_id)}
        data = {
            "message": "Thank you for contacting us. This chat is now ended.",
            "session_id": str(session_id),
            "client_id": "c-close",
            "end_chat": True,
            "request_rating": True,
        }

        with patch.object(agent_close, "emit_to_org_inbox", new=AsyncMock()) as announce:
            await widget_chat.handle_agent_message("test_sid", data)
            # The same close sent again (a late, queued emit) changes nothing
            await widget_chat.handle_agent_message("test_sid", data)

        session = SessionToAgentRepository(db).get_session(str(session_id))
        db.refresh(session)
        assert session.status == SessionStatus.CLOSED
        closing = db.query(ChatHistory).filter_by(session_id=session_id, message_type="system").one()
        assert closing.message == agent_close.closing_message(True)
        assert closing.attributes["end_chat"] is True
        announce.assert_awaited_once_with(
            'room_event', {'type': 'closed', 'session_id': str(session_id)},
            test_widget.organization_id, test_user.id)

        responses = [c.args[1] for c in mock_sio.emit.call_args_list if c.args[0] == 'chat_response']
        assert len(responses) == 1
        assert responses[0]['end_chat'] is True
        assert responses[0]['request_rating'] is True
        acks = [c.args[1] for c in mock_sio.emit.call_args_list if c.args[0] == 'agent_message_stored']
        assert acks == [{"session_id": str(session_id), "client_id": "c-close", "message_id": closing.id}]


@pytest.mark.asyncio
async def test_agent_message_tells_the_sender_its_stored_id(db, test_widget, test_customer, test_user,
                                                            mock_sio, monkeypatch):
    """The inbox pushes a sent message before it has an id; this ack (keyed by
    the client's own id) is what lets receipts and errors find it exactly."""
    from app.api import widget_chat
    from app.models.chat_history import ChatHistory
    from app.services import message_delivery

    monkeypatch.setattr(widget_chat, "sio", mock_sio)

    monkeypatch.setattr(widget_reply, "sio", mock_sio)

    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    monkeypatch.setattr(message_delivery, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    session_id = uuid4()
    from app.repositories.session_to_agent import SessionToAgentRepository
    SessionToAgentRepository(db).create_session(
        session_id=session_id, agent_id=test_widget.agent_id, customer_id=test_customer.id,
        user_id=test_user.id, organization_id=test_widget.organization_id)
    mock_sio.get_session.return_value = {
        "user_id": str(test_user.id), "organization_id": str(test_widget.organization_id)}

    await widget_chat.handle_agent_message("test_sid", {
        "message": "On it", "session_id": str(session_id), "client_id": "c-123"})

    stored = db.query(ChatHistory).filter_by(session_id=session_id, message_type="agent").one()
    acks = [c for c in mock_sio.emit.call_args_list if c.args[0] == "agent_message_stored"]
    assert len(acks) == 1
    assert acks[0].args[1] == {"session_id": str(session_id), "client_id": "c-123",
                               "message_id": stored.id}
    assert acks[0].kwargs["to"] == "test_sid"


@pytest.mark.asyncio
@pytest.mark.parametrize("grant,same_org,joins", [
    ("view_unassigned_chats", True, True),
    ("view_all_chats", True, True),
    (None, True, False),                      # can't see chats nobody owns
    ("view_unassigned_chats", False, False),  # someone else's org
])
async def test_org_inbox_room_is_for_people_who_see_unowned_chats(
        db, test_user, test_role, test_organization, mock_sio, monkeypatch, grant, same_org, joins):
    from app.api import widget_chat
    from app.models.permission import Permission

    test_user.role_id = test_role.id  # this module's test_user has no role
    if grant:
        permission = Permission(name=grant)
        db.add(permission)
        test_role.permissions = [*test_role.permissions, permission]
    db.commit()
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    mock_sio.enter_room = AsyncMock()
    mock_sio.get_session.return_value = {
        "user_id": str(test_user.id), "organization_id": str(test_organization.id)}
    org = test_organization.id if same_org else uuid4()

    await widget_chat.handle_join_room("sid-1", {"session_id": f"org_inbox_{org}"})

    assert mock_sio.enter_room.await_count == (1 if joins else 0)


@pytest.mark.asyncio
async def test_widget_connect_refuses_a_widget_bound_to_another_orgs_agent(
        db, test_widget, test_customer, mock_sio, monkeypatch):
    """Issue #405: a widget pointing at another tenant's agent never opens a chat"""
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    other_org = Organization(name="Other Org", domain="other.com", timezone="UTC")
    db.add(other_org)
    db.commit()
    foreign = AgentRepository(db).create_agent(
        name="Foreign", agent_type=AgentType.CUSTOMER_SUPPORT, instructions=["x"], org_id=other_org.id)
    test_widget.agent_id = foreign.id
    db.commit()
    monkeypatch.setattr(widget_chat, "authenticate_socket_conversation_token", AsyncMock(return_value=(
        str(test_widget.id), str(test_widget.organization_id), str(test_customer.id), "test_token")))
    _accept_conversation_token(monkeypatch)
    create_session = MagicMock()
    monkeypatch.setattr(
        "app.repositories.session_to_agent.SessionToAgentRepository.create_session", create_session)

    assert await widget_chat.widget_connect("test_sid", {}, {"conversation_token": "test_token"}) is False
    create_session.assert_not_called()
    mock_sio.enter_room.assert_not_called()


@pytest.mark.asyncio
async def test_a_test_workspace_over_its_daily_conversations_starts_no_more(
    db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch
):
    """The visitor is told why; the message isn't stored, nobody is paged,
    no model runs. A conversation already under way carries on."""
    from app.api import widget_chat

    session_id = _open_widget_chat(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch)
    monkeypatch.setattr(widget_chat, "new_conversation_refusal", lambda _db, org_id: "Reached today's limit.")
    with patch("app.services.widget_reply.ChatAgent.create_async", AsyncMock()) as create_async, \
         patch("app.api.widget_chat.notify_new_chat", AsyncMock()) as paged:
        await widget_chat.handle_widget_chat("test_sid", {"message": "hello"})
        create_async.assert_not_awaited()
        paged.assert_not_awaited()

    replies = [c for c in mock_sio.emit.call_args_list if c[0][0] == 'chat_response']
    assert replies[-1][0][1]["message"] == "Reached today's limit."
    assert replies[-1][0][1]["type"] == "test_workspace_limit"
    assert await ChatRepository(db).get_session_history(str(session_id)) == []
