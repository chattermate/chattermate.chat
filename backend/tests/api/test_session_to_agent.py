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
from fastapi.testclient import TestClient
from app.database import get_db
from fastapi import FastAPI, status
from app.models.user import User
from app.models.role import Role
from app.models.permission import Permission, role_permissions
from app.models.session_to_agent import SessionToAgent, SessionStatus
from app.models.chat_history import ChatHistory
from app.models.agent import Agent, AgentType
from app.models.customer import Customer
from uuid import UUID, uuid4
from app.api import session_to_agent as session_to_agent_router
from app.core.auth import get_current_user, require_permissions
from typing import Generator
from datetime import datetime, timezone
from app.models.schemas.chat import ChatDetailResponse, CustomerInfo, AgentInfo, Message
from tests.conftest import engine, TestingSessionLocal, create_tables, Base
from app.models.organization import Organization
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services import ai_pause
from unittest.mock import MagicMock, patch

# Create a test FastAPI app
app = FastAPI()
app.include_router(
    session_to_agent_router.router,
    prefix="/api/v1/session-to-agent",
    tags=["session-to-agent"]
)

@pytest.fixture(scope="function")
def db() -> Generator:
    """Create a fresh database for each test."""
    # Drop all tables first
    Base.metadata.drop_all(bind=engine)
    # Create tables except enterprise ones
    create_tables()
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture
def test_permissions(db) -> list[Permission]:
    """Create test permissions"""
    permissions = []
    # manage_all_chats, not "manage_chats": the latter was never in
    # Permission.default_permissions(), so the endpoint check it fed never
    # matched anyone. view_unassigned_chats is what lets an agent see (and
    # therefore claim) a chat the AI is still handling.
    for name in ["manage_all_chats", "manage_assigned_chats", "view_unassigned_chats"]:
        perm = Permission(
            name=name,
            description=f"Test permission for {name}"
        )
        db.add(perm)
        permissions.append(perm)
    db.commit()
    for p in permissions:
        db.refresh(p)
    return permissions

@pytest.fixture
def test_role_with_manage_chats(db, test_permissions) -> Role:
    """Create a test role with manage_all_chats permission"""
    role = Role(
        id=1,
        name="Manage Chats Role",
        description="Role with manage_all_chats permission",
        is_default=False
    )
    db.add(role)
    db.commit()

    # Add manage_all_chats permission
    manage_chats_perm = next(p for p in test_permissions if p.name == "manage_all_chats")
    db.execute(
        role_permissions.insert().values(
            role_id=role.id,
            permission_id=manage_chats_perm.id
        )
    )
    db.commit()
    db.refresh(role)
    return role

@pytest.fixture
def test_role_with_manage_assigned_chats(db, test_permissions) -> Role:
    """Create a test role with manage_assigned_chats permission"""
    role = Role(
        id=2,
        name="Manage Assigned Chats Role",
        description="Role with manage_assigned_chats permission",
        is_default=False
    )
    db.add(role)
    db.commit()

    # Add manage_assigned_chats + view_unassigned_chats, mirroring the seeded
    # Agent role: claiming an unclaimed chat requires being able to see it.
    for perm_name in ("manage_assigned_chats", "view_unassigned_chats"):
        perm = next(p for p in test_permissions if p.name == perm_name)
        db.execute(
            role_permissions.insert().values(
                role_id=role.id,
                permission_id=perm.id
            )
        )
    db.commit()
    db.refresh(role)
    return role

@pytest.fixture
def test_role_without_permissions(db) -> Role:
    """Create a test role without any permissions"""
    role = Role(
        id=3,
        name="No Permissions Role",
        description="Role without permissions",
        is_default=False
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return role

@pytest.fixture
def test_organization(db) -> Organization:
    """Create a test organization"""
    organization = Organization(
        id=uuid4(),
        name="Test Organization",
        domain="test.example.com",
        business_hours={"monday": {"start": "09:00", "end": "17:00"}},
        settings={"timezone": "UTC"}
    )
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization

@pytest.fixture
def user_with_manage_chats_permission(db, test_role_with_manage_chats, test_organization) -> User:
    """Create a test user with manage_chats permission"""
    user = User(
        id=uuid4(),
        email="manage_chats@example.com",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=test_organization.id,
        full_name="Manage Chats User",
        role_id=test_role_with_manage_chats.id
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@pytest.fixture
def user_with_manage_assigned_chats(db, test_role_with_manage_assigned_chats, test_organization, test_agent) -> User:
    """Create a test user with manage_assigned_chats permission"""
    user = User(
        id=uuid4(),
        email="manage_assigned@example.com",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=test_organization.id,
        full_name="Manage Assigned Chats User",
        role_id=test_role_with_manage_assigned_chats.id
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@pytest.fixture
def regular_user(db, test_role_without_permissions, test_organization) -> User:
    """Create a test user without special permissions"""
    user = User(
        id=uuid4(),
        email="regular@example.com",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=test_organization.id,
        full_name="Regular User",
        role_id=test_role_without_permissions.id
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@pytest.fixture
def test_agent(db, test_organization) -> Agent:
    """Create a test agent"""
    agent = Agent(
        id=uuid4(),
        name="Test Agent",
        display_name="Test Display Name",
        agent_type=AgentType.CUSTOMER_SUPPORT,
        instructions=["Test instruction"],
        is_active=True,
        organization_id=test_organization.id
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent

@pytest.fixture
def test_customer(db, test_organization) -> Customer:
    """Create a test customer"""
    customer = Customer(
        id=uuid4(),
        organization_id=test_organization.id,
        email="customer@example.com",
        full_name="Test Customer"
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer

@pytest.fixture
def create_chat_session(db, test_agent, test_customer):
    """Create a test chat session"""
    def _create_session():
        session = SessionToAgent(
            session_id=uuid4(),
            organization_id=test_agent.organization_id,
            customer_id=test_customer.id,
            agent_id=test_agent.id
        )
        db.add(session)
        db.commit()
        db.refresh(session)

        # Create a test message for the session
        message = ChatHistory(
            message="Test message",
            message_type="agent",
            session_id=session.session_id,
            organization_id=session.organization_id,
            agent_id=session.agent_id,
            customer_id=session.customer_id
        )
        db.add(message)
        db.commit()

        return session
    return _create_session

@pytest.fixture
def mock_chat_response(test_agent, test_customer) -> ChatDetailResponse:
    """Create a mock chat response"""
    return ChatDetailResponse(
        customer=CustomerInfo(
            id=test_customer.id,
            email=test_customer.email,
            full_name=test_customer.full_name
        ),
        agent=AgentInfo(
            id=test_agent.id,
            name=test_agent.name,
            display_name=test_agent.display_name
        ),
        messages=[
            Message(
                message="Test message",
                message_type="agent",
                created_at=datetime.now(),
                attributes={}
            )
        ],
        status=SessionStatus.OPEN,
        group_id=None,
        session_id=uuid4(),
        user_id=None,
        user_name=None,
        created_at=datetime.now(),
        updated_at=datetime.now()
    )

@pytest.fixture
def client(user_with_manage_chats_permission) -> TestClient:
    """Create test client with mocked dependencies.

    The takeover endpoint itself is the real one: these tests assert on the
    status codes it raises (403/404/400/500), so it must not be swapped for a
    stub. Do not rebuild the sub-router's routes here — the app copied them at
    include time, and on current FastAPI a late swap would replace the endpoint
    under test.
    """
    async def override_get_current_user():
        return user_with_manage_chats_permission

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.dependency_overrides[get_db] = lambda: TestingSessionLocal()

    return TestClient(app)

@pytest.fixture
def client_with_error_mock(user_with_manage_chats_permission, mock_chat_response) -> TestClient:
    """Create test client with error mocking capabilities"""
    async def override_get_current_user():
        return user_with_manage_chats_permission

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.dependency_overrides[get_db] = lambda: TestingSessionLocal()
    
    return TestClient(app)

def test_takeover_chat_success(client, db, user_with_manage_chats_permission, 
                             create_chat_session, mock_chat_response):
    """Test successful chat takeover"""
    # Create test data
    session = create_chat_session()
    
    # Test takeover with direct auth
    response = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    
    print("Response:", response.json())  # Add this line to print the error message
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert isinstance(data, dict)
    assert "customer" in data
    assert "agent" in data
    assert "messages" in data
    assert "status" in data
    assert data["status"] == SessionStatus.OPEN.value

def test_takeover_chat_no_permission(client, db, regular_user, create_chat_session):
    """Test chat takeover with insufficient permissions"""
    session = create_chat_session()
    
    # Override get_current_user to return regular_user
    async def override_get_current_user():
        return regular_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    # Test takeover
    response = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "Not enough permissions" in response.json()["detail"]

def test_takeover_chat_invalid_session(client, db, user_with_manage_chats_permission):
    """Test chat takeover with invalid session ID"""
    # Test takeover with invalid session ID
    invalid_session_id = str(uuid4())

    response = client.post(
        f"/api/v1/session-to-agent/{invalid_session_id}/takeover"
    )
    
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "Chat session not found" in response.json()["detail"]

def test_takeover_chat_unauthorized(client, db, create_chat_session):
    """Test chat takeover without authentication"""
    session = create_chat_session()
    
    # Remove all dependency overrides
    app.dependency_overrides = {}
    
    # Test takeover without auth
    response = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

def test_takeover_chat_with_manage_assigned_chats(client, db, 
                                                user_with_manage_assigned_chats, 
                                                create_chat_session,
                                                mock_chat_response):
    """Test chat takeover with manage_assigned_chats permission"""
    session = create_chat_session()
    
    # Override get_current_user to return user with manage_assigned_chats
    async def override_get_current_user():
        return user_with_manage_assigned_chats
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    # Test takeover
    response = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    
    print("Response:", response.json())  # Add this line to print the error message
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert isinstance(data, dict)
    assert "customer" in data
    assert "agent" in data
    assert "messages" in data
    assert "status" in data
    assert data["status"] == SessionStatus.OPEN.value

def test_takeover_chat_update_failure(client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session):
    """Test chat takeover when session update fails"""
    session = create_chat_session()
    
    # Mock the repository to simulate update failure
    def mock_takeover_session(*args, **kwargs):
        return False
    
    with patch('app.repositories.session_to_agent.SessionToAgentRepository.takeover_session', 
               side_effect=mock_takeover_session):
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/takeover"
        )
    
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Failed to take over chat" in response.json()["detail"]

def test_takeover_chat_details_failure(client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session):
    """Test chat takeover when getting chat details fails"""
    session = create_chat_session()
    
    # Mock the repository to simulate chat details failure
    def mock_get_chat_detail(*args, **kwargs):
        return None
    
    with patch('app.repositories.chat.ChatRepository.get_chat_detail', 
               side_effect=mock_get_chat_detail):
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/takeover"
        )
    
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "Failed to get chat details after takeover" in response.json()["detail"]

def test_takeover_chat_unexpected_error(client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session):
    """Test chat takeover with unexpected error"""
    session = create_chat_session()
    
    # Mock the repository to simulate unexpected error
    def mock_get_session(*args, **kwargs):
        raise Exception("Unexpected error occurred")
    
    with patch('app.repositories.session_to_agent.SessionToAgentRepository.get_session', 
               side_effect=mock_get_session):
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/takeover"
        )
    
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "Failed to take over chat" in response.json()["detail"]

def test_takeover_chat_already_taken(client, db, user_with_manage_chats_permission, create_chat_session):
    """Test chat takeover when session is already taken"""
    session = create_chat_session()
    
    # First takeover should succeed
    response1 = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    assert response1.status_code == status.HTTP_200_OK
    
    # Second takeover should fail
    response2 = client.post(
        f"/api/v1/session-to-agent/{session.session_id}/takeover"
    )
    assert response2.status_code == status.HTTP_400_BAD_REQUEST
    assert "Failed to take over chat" in response2.json()["detail"]

def test_takeover_chat_closed_session(client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session):
    """Test chat takeover when session is closed"""
    session = create_chat_session()
    
    # Close the session
    session_repo = SessionToAgentRepository(db)
    session_repo.update_session_status(session.session_id, SessionStatus.CLOSED)
    
    # Mock the repository to simulate takeover failure
    def mock_takeover_session(*args, **kwargs):
        return False
    
    with patch('app.repositories.session_to_agent.SessionToAgentRepository.takeover_session', 
               side_effect=mock_takeover_session):
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/takeover"
        )
    
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Failed to take over chat" in response.json()["detail"] 

@pytest.fixture
def other_org_user(db, test_role_with_manage_chats) -> User:
    """A user (and their org) entirely separate from the caller's."""
    other_org = Organization(
        id=uuid4(),
        name="Other Organization",
        domain="other.example.com",
        business_hours={},
        settings={}
    )
    db.add(other_org)
    db.commit()

    user = User(
        id=uuid4(),
        email="outsider@example.com",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=other_org.id,
        full_name="Outsider",
        role_id=test_role_with_manage_chats.id
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _assigned_session(db, create_chat_session, user):
    """An open session already handled by a human — reassignable."""
    session = create_chat_session()
    session.user_id = user.id
    db.commit()
    db.refresh(session)
    return session


def test_reassign_chat_success(client_with_error_mock, db, user_with_manage_chats_permission,
                               user_with_manage_assigned_chats, create_chat_session):
    """Reassigning to a colleague in the same org pushes them a notification"""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    with patch('app.api.session_to_agent.notify_chat_assigned') as mock_notify:
        mock_notify.return_value = None
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(user_with_manage_assigned_chats.id)}
        )

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.user_id == user_with_manage_assigned_chats.id
    assert mock_notify.called


def test_reassign_notifies_previous_assignee_not_new_one(
    client_with_error_mock, db, user_with_manage_chats_permission,
    user_with_manage_assigned_chats, create_chat_session
):
    """The 'reassigned_from_you' event must target the PREVIOUS owner's room.

    reassign_session mutates the loaded session in place, so reading
    session.user_id after it would wrongly point at the new assignee.
    """
    from unittest.mock import AsyncMock
    previous = user_with_manage_chats_permission
    new = user_with_manage_assigned_chats
    session = _assigned_session(db, create_chat_session, previous)

    with patch('app.api.session_to_agent.notify_chat_assigned', new=AsyncMock()), \
         patch('app.api.session_to_agent.sio.emit', new=AsyncMock()) as mock_emit:
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(new.id)}
        )

    assert response.status_code == status.HTTP_200_OK

    from_you = [
        c for c in mock_emit.call_args_list
        if c.args and isinstance(c.args[1], dict)
        and c.args[1].get('type') == 'reassigned_from_you'
    ]
    assert len(from_you) == 1, "expected exactly one reassigned_from_you emit"
    assert from_you[0].kwargs.get('room') == f"user_{previous.id}"
    assert from_you[0].kwargs.get('room') != f"user_{new.id}"
    # The dashboard listens on /agent only: an event on / never reaches it
    agent_events = [c for c in mock_emit.call_args_list if str(c.kwargs.get('room', '')).startswith('user_')]
    assert agent_events and all(c.kwargs.get('namespace') == '/agent' for c in agent_events)


def test_reassign_to_same_user_skips_from_you_event(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """Reassigning a chat to its current owner is a no-op — no contradictory ping."""
    from unittest.mock import AsyncMock
    owner = user_with_manage_chats_permission
    session = _assigned_session(db, create_chat_session, owner)

    with patch('app.api.session_to_agent.notify_chat_assigned', new=AsyncMock()), \
         patch('app.api.session_to_agent.sio.emit', new=AsyncMock()) as mock_emit:
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(owner.id)}
        )

    assert response.status_code == status.HTTP_200_OK
    from_you = [
        c for c in mock_emit.call_args_list
        if c.args and isinstance(c.args[1], dict)
        and c.args[1].get('type') == 'reassigned_from_you'
    ]
    assert from_you == []


def test_reassign_chat_other_org_session(client_with_error_mock, db, other_org_user,
                                         user_with_manage_assigned_chats,
                                         user_with_manage_chats_permission, create_chat_session):
    """A session belonging to another org is invisible, not reassignable"""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)
    session.organization_id = other_org_user.organization_id
    db.commit()

    response = client_with_error_mock.post(
        f"/api/v1/session-to-agent/{session.session_id}/reassign",
        params={"to_user_id": str(user_with_manage_assigned_chats.id)}
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"] == "Chat session not found"
    db.refresh(session)
    assert session.user_id == user_with_manage_chats_permission.id


def test_reassign_chat_target_in_another_org(client_with_error_mock, db, other_org_user,
                                             user_with_manage_chats_permission, create_chat_session):
    """A chat can't be handed to someone outside the caller's org"""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    response = client_with_error_mock.post(
        f"/api/v1/session-to-agent/{session.session_id}/reassign",
        params={"to_user_id": str(other_org_user.id)}
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["detail"] == "User not found"
    db.refresh(session)
    assert session.user_id == user_with_manage_chats_permission.id


def test_reassign_chat_unknown_target(client_with_error_mock, db,
                                      user_with_manage_chats_permission, create_chat_session):
    """An unknown user id is a 404, and a malformed one isn't a 500"""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    for target in (str(uuid4()), "not-a-uuid"):
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": target}
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND, target
        assert response.json()["detail"] == "User not found"


def test_reassign_chat_no_permission(client_with_error_mock, db, regular_user,
                                     user_with_manage_chats_permission,
                                     user_with_manage_assigned_chats, create_chat_session):
    """Without a manage grant, reassignment is forbidden"""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    async def override_get_current_user():
        return regular_user

    app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(user_with_manage_assigned_chats.id)}
        )
    finally:
        app.dependency_overrides[get_current_user] = lambda: user_with_manage_chats_permission

    assert response.status_code == status.HTTP_403_FORBIDDEN


def _route_to_human(client, session):
    return client.post(f"/api/v1/session-to-agent/{session.session_id}/route-to-human")


def test_route_to_human_queues_the_chat_without_claiming_it(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """The AI stops answering, but the chat stays claimable by anyone."""
    from unittest.mock import AsyncMock
    session = create_chat_session()

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()) as mock_notify:
        response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.status == SessionStatus.TRANSFERRED
    # Not claimed: every backend guard reads "a human has this" off user_id.
    assert session.user_id is None
    assert mock_notify.called


def test_route_to_human_asks_an_anonymous_visitor_for_contact_details(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session, test_customer
):
    """Handed to the team, nobody on it yet: the widget asks for the name and
    email we lack, so the team can still reach a visitor who leaves (#543)."""
    from unittest.mock import AsyncMock
    session = create_chat_session()
    test_customer.full_name = None
    test_customer.email = f"{test_customer.id}@noemail.com"
    db.commit()

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()), \
         patch('app.services.widget_reply.sio.emit', new=AsyncMock()) as emit:
        response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    forms = [c for c in emit.await_args_list if c.args[0] == 'display_form']
    assert len(forms) == 1
    form = forms[0].args[1]
    assert form['session_id'] == str(session.session_id)
    assert [f['name'] for f in form['form_data']['fields']] == ['email', 'name']
    assert forms[0].kwargs['room'] == str(session.session_id)


def test_route_to_human_asks_a_known_visitor_nothing(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    from unittest.mock import AsyncMock
    session = create_chat_session()

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()), \
         patch('app.services.widget_reply.sio.emit', new=AsyncMock()) as emit:
        assert _route_to_human(client_with_error_mock, session).status_code == status.HTTP_200_OK

    assert not [c for c in emit.await_args_list if c.args[0] == 'display_form']


def test_route_to_human_is_idempotent(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """A second click must not re-notify the team."""
    from unittest.mock import AsyncMock
    session = create_chat_session()

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()):
        assert _route_to_human(client_with_error_mock, session).status_code == status.HTTP_200_OK

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()) as mock_notify:
        response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not mock_notify.called


def test_route_to_human_refuses_a_chat_a_human_holds(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """Someone is already on it — there is no AI to stop."""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    db.refresh(session)
    assert session.user_id == user_with_manage_chats_permission.id


def test_route_to_human_refuses_a_closed_chat(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    session = create_chat_session()
    session.status = SessionStatus.CLOSED
    db.commit()

    response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    db.refresh(session)
    assert session.status == SessionStatus.CLOSED


def test_route_to_human_no_permission(
    client_with_error_mock, db, regular_user, user_with_manage_chats_permission,
    create_chat_session
):
    session = create_chat_session()

    async def override_get_current_user():
        return regular_user

    app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = _route_to_human(client_with_error_mock, session)
    finally:
        app.dependency_overrides[get_current_user] = lambda: user_with_manage_chats_permission

    assert response.status_code == status.HTTP_403_FORBIDDEN
    db.refresh(session)
    assert session.status == SessionStatus.OPEN


def test_route_to_human_other_org_session(
    client_with_error_mock, db, other_org_user, user_with_manage_chats_permission,
    create_chat_session
):
    """A guessable session id must not let an outsider touch the chat."""
    session = create_chat_session()

    async def override_get_current_user():
        return other_org_user

    app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = _route_to_human(client_with_error_mock, session)
    finally:
        app.dependency_overrides[get_current_user] = lambda: user_with_manage_chats_permission

    assert response.status_code == status.HTTP_404_NOT_FOUND
    db.refresh(session)
    assert session.status == SessionStatus.OPEN


def test_takeover_notifies_a_channel_customer_but_not_the_widget(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """The widget shows handover in its own UI; only channels need telling.

    Both cases share one helper now, so this pins the skip in place.
    """
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult

    web_session = create_chat_session()
    channel_session = create_chat_session()
    channel_session.channel = 'telegram'
    # The message comes with Transfer to Human (services/handover_notice.py)
    channel_session.agent.transfer_to_human = True
    db.commit()

    with patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as mock_deliver:
        client_with_error_mock.post(
            f"/api/v1/session-to-agent/{web_session.session_id}/takeover")
        assert not mock_deliver.called

        client_with_error_mock.post(
            f"/api/v1/session-to-agent/{channel_session.session_id}/takeover")
        assert mock_deliver.called


def test_route_to_human_tells_a_channel_customer_someone_is_coming(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """Queued is not the same as connected — the holding line says so."""
    from unittest.mock import AsyncMock
    from app.services.human_routing import QUEUED_FOR_HUMAN_NOTICE
    from app.services.message_delivery import DeliveryResult

    session = create_chat_session()
    session.channel = 'telegram'
    db.commit()

    with patch('app.services.human_routing.notify_chat_event', new=AsyncMock()), \
         patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as mock_deliver:
        response = _route_to_human(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    assert mock_deliver.called
    assert mock_deliver.call_args.args[2]['message'] == QUEUED_FOR_HUMAN_NOTICE


def _release(client, session):
    return client.post(f"/api/v1/session-to-agent/{session.session_id}/release")


def test_release_hands_a_taken_over_chat_back_to_the_ai(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """Nobody holds it afterwards, so the AI answers the next message, and the
    visitor is told in the widget too (channels_only=False)."""
    from unittest.mock import AsyncMock
    from app.api.session_to_agent import BACK_TO_AI_NOTICE
    from app.services.message_delivery import DeliveryResult

    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    with patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as mock_deliver:
        response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["user_id"] is None
    db.refresh(session)
    assert session.user_id is None
    assert session.group_id is None
    assert session.status == SessionStatus.OPEN
    assert mock_deliver.call_args.args[2]['message'] == BACK_TO_AI_NOTICE
    # Messages are encrypted at rest, so compare after reading them
    thread = db.query(ChatHistory).filter(ChatHistory.session_id == session.session_id).all()
    assert [m.message_type for m in thread if m.message == BACK_TO_AI_NOTICE] == ['bot']


def test_release_takes_a_chat_out_of_the_queue(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """A chat waiting for the team can go back to the AI without anyone taking it."""
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult

    session = create_chat_session()
    session.status = SessionStatus.TRANSFERRED
    db.commit()

    with patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))):
        response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.status == SessionStatus.OPEN


def test_release_lets_a_paused_ai_answer_again_without_telling_the_customer(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """They were never told that a person had joined."""
    from unittest.mock import AsyncMock

    session = create_chat_session()
    session.ai_paused_until = ai_pause.NO_END
    db.commit()

    with patch('app.services.human_routing.deliver_to_customer', new=AsyncMock()) as mock_deliver, \
         patch('app.api.session_to_agent.emit_to_org_inbox', new=AsyncMock()) as emitted:
        response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.ai_paused_until is None
    assert not mock_deliver.called
    assert emitted.await_args.args[1] == {'type': 'ai_resumed', 'session_id': str(session.session_id)}


def test_release_ends_the_pause_of_a_chat_someone_holds(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult

    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)
    session.ai_paused_until = ai_pause.NO_END
    db.commit()

    with patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as mock_deliver:
        response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.ai_paused_until is None and session.user_id is None
    assert mock_deliver.called


def test_release_of_a_pause_that_has_ended_has_nothing_to_hand_back(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    session = create_chat_session()
    session.ai_paused_until = datetime(2020, 1, 1, tzinfo=timezone.utc)
    db.commit()

    response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "The AI is already handling this chat"


@pytest.mark.parametrize("state, detail", [
    ("closed", "This chat is closed"),
    ("ai", "The AI is already handling this chat"),
    ("human_only_agent", "This agent doesn't answer with AI"),
    ("offline_agent", "This agent is offline"),
    ("no_agent", "This chat has no agent"),
])
def test_release_refuses_when_there_is_nothing_to_hand_back(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session,
    test_agent, state, detail
):
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)
    if state == "closed":
        session.status = SessionStatus.CLOSED
    elif state == "ai":
        session.user_id = None
    elif state == "offline_agent":
        test_agent.is_active = False
    elif state == "no_agent":
        session.agent_id = None
    else:
        test_agent.ai_replies_enabled = False
    db.commit()

    response = _release(client_with_error_mock, session)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == detail


def test_release_needs_the_permission_to_manage_chats(
    client_with_error_mock, db, regular_user, user_with_manage_chats_permission, create_chat_session
):
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    async def override_get_current_user():
        return regular_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = _release(client_with_error_mock, session)
    finally:
        app.dependency_overrides[get_current_user] = lambda: user_with_manage_chats_permission

    assert response.status_code == status.HTTP_403_FORBIDDEN
    db.refresh(session)
    assert session.user_id == user_with_manage_chats_permission.id


def test_assigning_a_waiting_chat_gives_it_to_that_teammate(
    client_with_error_mock, db, user_with_manage_chats_permission,
    user_with_manage_assigned_chats, create_chat_session
):
    """"Assign to…" on a chat nobody holds: it becomes theirs, and the widget is
    told a person joined, not that it was moved from someone."""
    from unittest.mock import AsyncMock

    session = create_chat_session()
    session.status = SessionStatus.TRANSFERRED
    db.commit()

    with patch('app.api.session_to_agent.notify_chat_assigned', new=AsyncMock()), \
         patch('app.api.session_to_agent.sio.emit', new=AsyncMock()) as mock_emit:
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(user_with_manage_assigned_chats.id)}
        )

    assert response.status_code == status.HTTP_200_OK
    db.refresh(session)
    assert session.user_id == user_with_manage_assigned_chats.id
    assert session.status == SessionStatus.OPEN
    widget_events = [c.args[0] for c in mock_emit.call_args_list if c.kwargs.get('namespace') == '/widget']
    assert widget_events == ['handle_taken_over']


def test_a_closed_chat_cannot_be_assigned(
    client_with_error_mock, db, user_with_manage_chats_permission,
    user_with_manage_assigned_chats, create_chat_session
):
    session = create_chat_session()
    session.status = SessionStatus.CLOSED
    db.commit()

    response = client_with_error_mock.post(
        f"/api/v1/session-to-agent/{session.session_id}/reassign",
        params={"to_user_id": str(user_with_manage_assigned_chats.id)}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "This chat is closed"


def test_assigning_stays_inside_what_the_callers_inbox_shows(
    client_with_error_mock, db, user_with_manage_chats_permission,
    user_with_manage_assigned_chats, create_chat_session
):
    """Someone who sees only their own chats, their group's and the AI queue
    cannot take a chat a teammate holds by assigning it to themselves: it is
    not in their inbox, and taking it over would be refused too."""
    session = _assigned_session(db, create_chat_session, user_with_manage_chats_permission)

    async def override_get_current_user():
        return user_with_manage_assigned_chats
    app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = client_with_error_mock.post(
            f"/api/v1/session-to-agent/{session.session_id}/reassign",
            params={"to_user_id": str(user_with_manage_assigned_chats.id)}
        )
    finally:
        app.dependency_overrides[get_current_user] = lambda: user_with_manage_chats_permission

    assert response.status_code == status.HTTP_404_NOT_FOUND
    db.refresh(session)
    assert session.user_id == user_with_manage_chats_permission.id


def _reopen(client, session):
    return client.post(f"/api/v1/session-to-agent/{session.session_id}/reopen")


def test_reopen_opens_a_closed_chat_held_by_whoever_reopened_it(
    client_with_error_mock, db, user_with_manage_chats_permission, create_chat_session
):
    """They reply next, so the AI stays out; the other inboxes hear of it, the
    customer isn't told."""
    from unittest.mock import AsyncMock
    session = create_chat_session()
    session.group_id = None
    session.status = SessionStatus.CLOSED
    db.commit()
    db.refresh(session)
    assert session.closed_at is not None
    # Snoozed before it closed: reopened, it shows now
    from datetime import timedelta, timezone
    session.snoozed_until = datetime.now(timezone.utc) + timedelta(days=7)
    db.commit()

    with patch('app.api.session_to_agent.emit_to_org_inbox', new=AsyncMock()) as announce, \
         patch('app.services.human_routing.deliver_to_customer', new=AsyncMock()) as deliver:
        response = _reopen(client_with_error_mock, session)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "open"
    assert response.json()["user_id"] == str(user_with_manage_chats_permission.id)
    db.refresh(session)
    assert (session.status, session.user_id, session.closed_at, session.snoozed_until) == (
        SessionStatus.OPEN, user_with_manage_chats_permission.id, None, None)
    announce.assert_awaited_once_with(
        'room_event', {'type': 'reopened', 'session_id': str(session.session_id)}, session.organization_id)
    deliver.assert_not_awaited()


@pytest.mark.parametrize("chat_status", [SessionStatus.OPEN, SessionStatus.TRANSFERRED])
def test_reopen_refuses_a_chat_that_is_not_closed(
    client_with_error_mock, db, create_chat_session, chat_status
):
    session = create_chat_session()
    session.status = chat_status
    db.commit()
    response = _reopen(client_with_error_mock, session)
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "This chat is already open"


def test_reopen_needs_the_permission_to_manage_chats(
    client_with_error_mock, db, regular_user, create_chat_session
):
    session = create_chat_session()
    session.status = SessionStatus.CLOSED
    db.commit()

    async def override_get_current_user():
        return regular_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    response = _reopen(client_with_error_mock, session)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    db.refresh(session)
    assert session.status == SessionStatus.CLOSED


def test_reopen_another_organizations_chat_is_not_found(
    client_with_error_mock, db, other_org_user, create_chat_session
):
    session = create_chat_session()
    session.status = SessionStatus.CLOSED
    db.commit()

    async def override_get_current_user():
        return other_org_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    assert _reopen(client_with_error_mock, session).status_code == status.HTTP_404_NOT_FOUND


# ---- Editing a sent reply ----

def _sent_reply(db, session, author, text="Your refund is on its way", minutes_ago=2, **fields):
    from datetime import timedelta, timezone
    message = ChatHistory(message=text, message_type=fields.pop('message_type', 'agent'), session_id=session.session_id,
                          organization_id=session.organization_id, agent_id=session.agent_id,
                          customer_id=session.customer_id, user_id=author.id if author else None,
                          created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago), **fields)
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def _edit(client, session, message, text):
    return client.patch(f"/api/v1/session-to-agent/{session.session_id}/messages/{message.id}", json={"message": text})


@pytest.fixture
def held_chat(db, create_chat_session, user_with_manage_chats_permission):
    session = create_chat_session()
    session.user_id = user_with_manage_chats_permission.id
    db.commit()
    return session


@pytest.fixture
def announced():
    from unittest.mock import AsyncMock
    with patch('app.services.message_edits.sio.emit', new=AsyncMock()) as widget, \
         patch('app.services.message_edits.emit_to_org_inbox', new=AsyncMock()) as inbox:
        yield widget, inbox


def test_an_edited_web_reply_changes_for_the_customer_and_keeps_the_original(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    widget, inbox = announced
    reply = _sent_reply(db, held_chat, user_with_manage_chats_permission)

    response = _edit(client_with_error_mock, held_chat, reply, "  Your refund reaches you in 3 days  ")

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["message"] == "Your refund reaches you in 3 days"
    assert response.json()["attributes"]["edited_at"]
    db.refresh(reply)
    assert (reply.message, reply.original_message) == ("Your refund reaches you in 3 days", "Your refund is on its way")
    sent = widget.await_args
    assert sent.args[0] == 'message_edited'
    assert sent.args[1]["message_id"] == reply.id and sent.args[1]["message"] == "Your refund reaches you in 3 days"
    assert sent.kwargs == {'room': str(held_chat.session_id), 'namespace': '/widget'}
    assert inbox.await_args.args[1] == {'type': 'message_edited', 'session_id': str(held_chat.session_id)}

    # A second edit keeps the very first text
    _edit(client_with_error_mock, held_chat, reply, "Refund sent")
    db.refresh(reply)
    assert (reply.message, reply.original_message) == ("Refund sent", "Your refund is on its way")


def test_only_your_own_reply_can_be_edited(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, regular_user, announced
):
    teammate_reply = _sent_reply(db, held_chat, regular_user)
    customer_message = _sent_reply(db, held_chat, None, text="Where is my refund?", message_type='user')
    ai_reply = _sent_reply(db, held_chat, None, text="Let me check.", message_type='bot')
    for message in (teammate_reply, customer_message, ai_reply):
        response = _edit(client_with_error_mock, held_chat, message, "Changed")
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["detail"] == "You can only edit a reply you sent"
        db.refresh(message)
        assert message.original_message is None
    announced[0].assert_not_awaited()


def test_a_reply_can_be_edited_for_fifteen_minutes(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    old = _sent_reply(db, held_chat, user_with_manage_chats_permission, minutes_ago=16)
    response = _edit(client_with_error_mock, held_chat, old, "Too late")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "Replies can be edited for 15 minutes after sending"


def test_a_closed_chats_replies_stay_as_they_are(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    reply = _sent_reply(db, held_chat, user_with_manage_chats_permission)
    held_chat.status = SessionStatus.CLOSED
    db.commit()
    assert _edit(client_with_error_mock, held_chat, reply, "Changed").json()["detail"] == "This chat is closed"


def test_a_channel_that_cant_change_a_sent_message_refuses(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    held_chat.channel = 'whatsapp'
    db.commit()
    reply = _sent_reply(db, held_chat, user_with_manage_chats_permission, external_message_id='wamid.1')
    response = _edit(client_with_error_mock, held_chat, reply, "Changed")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "This channel can't change a message once it's sent"


class TestEditOnAChannelThatCan:
    """Telegram, Slack: the platform's copy changes first; when it won't,
    nothing changes."""

    @pytest.fixture
    def platform(self, db, held_chat):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, MagicMock
        from app.channels.base import SendResult
        held_chat.channel = 'telegram'
        db.commit()
        adapter = MagicMock(supports_edit=True, format_outbound=lambda text: text,
                            edit_text=AsyncMock(return_value=SendResult(ok=True)))
        conversation = SimpleNamespace(channel_account_id='acc')
        account = SimpleNamespace(is_active=True)
        with patch('app.services.message_edits.get_adapter', return_value=adapter), \
             patch('app.services.message_edits.ChannelConversationRepository.get_by_session', return_value=conversation), \
             patch('app.services.message_edits.ChannelAccountRepository.get_by_id', return_value=account):
            yield SimpleNamespace(adapter=adapter, conversation=conversation, account=account)

    def test_the_platforms_copy_changes(self, client_with_error_mock, db, held_chat,
                                        user_with_manage_chats_permission, platform, announced):
        reply = _sent_reply(db, held_chat, user_with_manage_chats_permission, external_message_id='77')
        assert _edit(client_with_error_mock, held_chat, reply, "Fixed").status_code == status.HTTP_200_OK
        platform.adapter.edit_text.assert_awaited_once_with(platform.account, platform.conversation, '77', "Fixed")

    @pytest.fixture
    def reply_with_a_link(self, db, held_chat, user_with_manage_chats_permission, platform):
        """Its file went as a link under the text."""
        from app.models.file_attachment import FileAttachment
        platform.adapter.media_limits, platform.adapter.max_text_length = {}, 300
        reply = _sent_reply(db, held_chat, user_with_manage_chats_permission, external_message_id='77')
        db.add(FileAttachment(file_url="/uploads/x", filename="manual.pdf", content_type="application/pdf",
                              file_size=10, chat_history_id=reply.id, organization_id=held_chat.organization_id))
        db.commit()
        return reply

    def test_the_links_to_its_files_stay(self, client_with_error_mock, held_chat, platform, announced,
                                         reply_with_a_link):
        assert _edit(client_with_error_mock, held_chat, reply_with_a_link, "Fixed").status_code == status.HTTP_200_OK
        sent = platform.adapter.edit_text.await_args.args[3]
        assert sent.startswith("Fixed\n\nmanual.pdf: http")

    def test_a_text_too_long_to_keep_them_is_refused(self, client_with_error_mock, held_chat, platform, announced,
                                                     reply_with_a_link):
        response = _edit(client_with_error_mock, held_chat, reply_with_a_link, "x" * 290)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        platform.adapter.edit_text.assert_not_awaited()

    def test_links_that_went_on_their_own_are_not_repeated(self, client_with_error_mock, held_chat, platform,
                                                           announced, reply_with_a_link):
        platform.adapter.max_text_length = 40
        _edit(client_with_error_mock, held_chat, reply_with_a_link, "Fixed")
        assert platform.adapter.edit_text.await_args.args[3] == "Fixed"

    def test_when_the_platform_refuses_nothing_changes(self, client_with_error_mock, db, held_chat,
                                                       user_with_manage_chats_permission, platform, announced):
        from app.channels.base import SendResult
        platform.adapter.edit_text.return_value = SendResult(ok=False, error="message can't be edited")
        reply = _sent_reply(db, held_chat, user_with_manage_chats_permission, external_message_id='77')
        response = _edit(client_with_error_mock, held_chat, reply, "Fixed")
        assert response.status_code == status.HTTP_502_BAD_GATEWAY
        db.refresh(reply)
        assert (reply.message, reply.original_message) == ("Your refund is on its way", None)
        announced[0].assert_not_awaited()

    def test_a_reply_sent_before_its_id_was_kept_cant_change(self, client_with_error_mock, db, held_chat,
                                                            user_with_manage_chats_permission, platform, announced):
        reply = _sent_reply(db, held_chat, user_with_manage_chats_permission)
        response = _edit(client_with_error_mock, held_chat, reply, "Fixed")
        assert response.status_code == status.HTTP_409_CONFLICT
        platform.adapter.edit_text.assert_not_awaited()


def test_a_blank_edit_or_another_chats_message_is_refused(
    client_with_error_mock, db, held_chat, create_chat_session, user_with_manage_chats_permission, announced
):
    reply = _sent_reply(db, held_chat, user_with_manage_chats_permission)
    assert _edit(client_with_error_mock, held_chat, reply, "   ").status_code == 422
    elsewhere = create_chat_session()
    other = _sent_reply(db, elsewhere, user_with_manage_chats_permission)
    assert _edit(client_with_error_mock, held_chat, other, "Changed").status_code == status.HTTP_404_NOT_FOUND


def test_an_edit_is_cleaned_as_a_sent_reply_is(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    reply = _sent_reply(db, held_chat, user_with_manage_chats_permission)
    response = _edit(client_with_error_mock, held_chat, reply, "Refund sent <script>alert(1)</script>")
    assert response.status_code == status.HTTP_200_OK
    db.refresh(reply)
    assert "<script" not in reply.message and "Refund sent" in reply.message

    unsafe = _edit(client_with_error_mock, held_chat, reply, "<script>alert(1)</script>")
    assert unsafe.status_code == status.HTTP_400_BAD_REQUEST
    db.refresh(reply)
    assert "Refund sent" in reply.message


def test_a_notice_sent_in_your_name_is_not_yours_to_edit(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, announced
):
    notice = _sent_reply(db, held_chat, user_with_manage_chats_permission,
                         text="You're now connected with a member of our team.", attributes={'source': 'system'})
    response = _edit(client_with_error_mock, held_chat, notice, "Changed")
    assert response.status_code == status.HTTP_403_FORBIDDEN
    announced[0].assert_not_awaited()


@pytest.mark.parametrize("channel, minutes", [(None, 15), ('web', 15), ('shopify', 15), ('telegram', 15), ('slack', 15),
                                              ('whatsapp', None), ('messenger', None), ('instagram', None),
                                              ('sms', None), ('email', None)])
def test_which_channels_can_edit(channel, minutes):
    from app.services.message_edits import edit_window_minutes
    assert edit_window_minutes(channel) == minutes


@pytest.mark.parametrize("transfer, enabled, own_text, expected", [
    (True, True, None, "You're now connected with a member of our team."),
    (True, True, "Hi, this is the Thailiving team.", "Hi, this is the Thailiving team."),
    (True, False, "Hi, this is the Thailiving team.", None),
    (False, True, None, None),
])
def test_takeover_on_a_channel_sends_the_agents_handover_message(
    client, db, test_agent, create_chat_session, transfer, enabled, own_text, expected
):
    """Default text, the agent's own, or nothing when it is switched off or the
    agent has no Transfer to Human; the thread holds exactly what the customer got."""
    test_agent.transfer_to_human = transfer
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    test_agent.handover_notice_enabled = enabled
    test_agent.handover_message = own_text
    session = create_chat_session()
    session.channel = 'line'
    db.commit()

    with patch('app.services.human_routing.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as deliver:
        response = client.post(f"/api/v1/session-to-agent/{session.session_id}/takeover")

    assert response.status_code == status.HTTP_200_OK
    notices = [m["message"] for m in response.json()["messages"]
               if (m.get("attributes") or {}).get("handover_notice")]
    if expected is None:
        assert notices == []
        deliver.assert_not_awaited()
    else:
        assert notices == [expected]
        assert deliver.await_args.args[2]["message"] == expected


def test_a_website_takeover_sends_no_handover_message(client, db, create_chat_session):
    """The widget shows a person joining in its own UI."""
    from unittest.mock import AsyncMock
    session = create_chat_session()
    with patch('app.services.human_routing.deliver_to_customer', new=AsyncMock()) as deliver:
        assert client.post(f"/api/v1/session-to-agent/{session.session_id}/takeover").status_code == 200
    deliver.assert_not_awaited()


# ---- Closing a chat (#614) ----

def _close(client, session, **body):
    return client.post(f"/api/v1/session-to-agent/{session.session_id}/close", json=body or None)


def _closing_messages(db, session):
    db.expire_all()
    return db.query(ChatHistory).filter(
        ChatHistory.session_id == session.session_id, ChatHistory.message_type == "system").all()


@pytest.fixture
def close_effects():
    """The close's announcements and its send to the customer."""
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    with patch('app.services.agent_close.emit_to_org_inbox', new=AsyncMock()) as announce, \
         patch('app.services.agent_close.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as deliver:
        yield announce, deliver


def test_close_answers_once_the_close_is_stored(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, close_effects
):
    """The inbox shows it closed from this answer, so it must be the saved state."""
    from app.services.agent_close import closing_message
    announce, deliver = close_effects

    response = _close(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "closed"
    db.refresh(held_chat)
    assert held_chat.status == SessionStatus.CLOSED
    assert held_chat.closed_at is not None
    [closing] = _closing_messages(db, held_chat)
    assert closing.message == closing_message(True)
    assert closing.user_id == user_with_manage_chats_permission.id
    assert closing.attributes == {"end_chat": True, "request_rating": True,
                                  "end_chat_reason": "AGENT_REQUEST",
                                  "end_chat_description": "Agent manually ended the chat"}
    assert response.json()["messages"][-1]["message"] == closing.message
    announce.assert_awaited_once_with(
        'room_event', {'type': 'closed', 'session_id': str(held_chat.session_id)},
        held_chat.organization_id, user_with_manage_chats_permission.id)
    deliver.assert_awaited_once()
    sent = deliver.await_args.args[2]
    assert (sent['message_id'], sent['end_chat'], sent['request_rating']) == (closing.id, True, True)


@pytest.mark.parametrize("channel,body,asks", [
    ("web", {}, True),
    ("shopify", {}, True),
    ("web", {"request_rating": False}, False),
    ("whatsapp", {}, False),  # no rating outside the widget
])
def test_close_asks_for_a_rating_only_where_the_widget_can_show_it(
    client_with_error_mock, db, held_chat, close_effects, channel, body, asks
):
    from app.services.agent_close import closing_message
    held_chat.channel = channel
    db.commit()

    assert _close(client_with_error_mock, held_chat, **body).status_code == status.HTTP_200_OK

    [closing] = _closing_messages(db, held_chat)
    assert closing.message == closing_message(asks)
    assert closing.attributes["request_rating"] is asks


def test_closing_twice_writes_and_sends_nothing_more(client_with_error_mock, db, held_chat, close_effects):
    """A retry after a lost answer, or a second click, finds it closed."""
    announce, deliver = close_effects
    assert _close(client_with_error_mock, held_chat).status_code == status.HTTP_200_OK

    again = _close(client_with_error_mock, held_chat)

    assert again.status_code == status.HTTP_200_OK
    assert again.json()["status"] == "closed"
    assert len(_closing_messages(db, held_chat)) == 1
    assert announce.await_count == 1
    assert deliver.await_count == 1


@pytest.mark.parametrize("holder", ["nobody", "teammate"])
def test_only_the_person_handling_a_chat_can_close_it(
    client_with_error_mock, db, create_chat_session, regular_user, close_effects, holder
):
    announce, deliver = close_effects
    session = create_chat_session()
    session.user_id = regular_user.id if holder == "teammate" else None
    db.commit()

    response = _close(client_with_error_mock, session)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["detail"] == "Only the person handling this chat can close it"
    db.refresh(session)
    assert session.status != SessionStatus.CLOSED
    assert _closing_messages(db, session) == []
    announce.assert_not_awaited()
    deliver.assert_not_awaited()


def test_close_needs_the_permission_to_manage_chats(
    client_with_error_mock, db, held_chat, regular_user, close_effects
):
    held_chat.user_id = regular_user.id
    db.commit()

    async def override_get_current_user():
        return regular_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    assert _close(client_with_error_mock, held_chat).status_code == status.HTTP_403_FORBIDDEN
    db.refresh(held_chat)
    assert held_chat.status != SessionStatus.CLOSED


def test_closing_another_organizations_chat_is_not_found(
    client_with_error_mock, db, held_chat, other_org_user, close_effects
):
    async def override_get_current_user():
        return other_org_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    assert _close(client_with_error_mock, held_chat).status_code == status.HTTP_404_NOT_FOUND
    db.refresh(held_chat)
    assert held_chat.status != SessionStatus.CLOSED


def test_a_close_that_cant_be_stored_leaves_the_chat_open(
    client_with_error_mock, db, held_chat, close_effects
):
    """Nothing is half-done: no status change, no closing message, nobody told."""
    announce, deliver = close_effects
    with patch('app.services.agent_close.ChatHistory', side_effect=RuntimeError("db down")):
        response = _close(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.json()["detail"] == "Failed to close the chat"
    db.refresh(held_chat)
    assert held_chat.status != SessionStatus.CLOSED
    assert _closing_messages(db, held_chat) == []
    announce.assert_not_awaited()
    deliver.assert_not_awaited()


def test_a_closing_message_that_cant_be_sent_still_closes_and_says_so(
    client_with_error_mock, db, held_chat
):
    """The close stands; the failed send is on the message, where the inbox shows it."""
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    held_chat.channel = "whatsapp"
    db.commit()
    failed = DeliveryResult(ok=False, reason="Outside the 24-hour window")
    with patch('app.services.agent_close.emit_to_org_inbox', new=AsyncMock()), \
         patch('app.services.agent_close.deliver_to_customer', new=AsyncMock(return_value=failed)), \
         patch('app.services.agent_close.report_delivery_failure', new=AsyncMock()) as report:
        response = _close(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    db.refresh(held_chat)
    assert held_chat.status == SessionStatus.CLOSED
    [closing] = _closing_messages(db, held_chat)
    report.assert_awaited_once_with(db_any(), closing.id, failed)


def test_once_stored_a_close_is_reported_done_whatever_fails_after(
    client_with_error_mock, db, held_chat
):
    """Announcing and sending come after the commit: their failures must not
    say "still open", or a retry finds it closed and the customer hears nothing."""
    from unittest.mock import AsyncMock
    with patch('app.services.agent_close.emit_to_org_inbox', new=AsyncMock(side_effect=RuntimeError("redis down"))), \
         patch('app.services.agent_close.deliver_to_customer', new=AsyncMock(side_effect=RuntimeError("timeout"))), \
         patch('app.services.agent_close.report_delivery_failure', new=AsyncMock()) as report:
        response = _close(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "closed"
    [closing] = _closing_messages(db, held_chat)
    report.assert_awaited_once()
    assert report.await_args.args[1] == closing.id
    assert report.await_args.args[2].ok is False


def test_a_failure_recording_the_unsent_closing_message_still_reports_it_closed(
    client_with_error_mock, db, held_chat
):
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    with patch('app.services.agent_close.emit_to_org_inbox', new=AsyncMock()), \
         patch('app.services.agent_close.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=False, reason="refused"))), \
         patch('app.services.agent_close.report_delivery_failure',
               new=AsyncMock(side_effect=RuntimeError("db down"))):
        response = _close(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "closed"


def db_any():
    from unittest.mock import ANY
    return ANY


# ---- Replying from the inbox ----

def _reply(client, session, message="On it", client_id="c-1", **body):
    return client.post(f"/api/v1/session-to-agent/{session.session_id}/messages",
                       json={"message": message, "client_id": client_id, **body})


def _replies(db, session):
    """Replies sent from the inbox (the fixture's thread has agent messages too)."""
    db.expire_all()
    return db.query(ChatHistory).filter(
        ChatHistory.session_id == session.session_id, ChatHistory.message_type == "agent",
        ChatHistory.client_id.isnot(None)).all()


@pytest.fixture
def reply_delivery():
    """The reply's send to the customer."""
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    with patch('app.services.agent_reply.deliver_to_customer',
               new=AsyncMock(return_value=DeliveryResult(ok=True))) as deliver:
        yield deliver


def test_a_reply_is_stored_then_sent_and_answered_with_its_row(
    client_with_error_mock, db, held_chat, user_with_manage_chats_permission, reply_delivery
):
    response = _reply(client_with_error_mock, held_chat, "On it", "c-1")

    assert response.status_code == status.HTTP_200_OK
    [stored] = _replies(db, held_chat)
    assert (stored.message, stored.client_id) == ("On it", "c-1")
    assert stored.user_id == user_with_manage_chats_permission.id
    body = response.json()
    assert body["message"]["id"] == stored.id
    assert body["message"]["client_id"] == "c-1"
    assert body["delivery_error"] is None
    reply_delivery.assert_awaited_once()
    sent = reply_delivery.await_args.args[2]
    assert (sent["message"], sent["message_id"], sent["message_type"]) == ("On it", stored.id, "agent")


def test_a_reply_sent_again_with_its_client_id_is_stored_and_sent_once(
    client_with_error_mock, db, held_chat, reply_delivery
):
    """Retry after a lost answer: the customer must not get it twice."""
    first = _reply(client_with_error_mock, held_chat, "On it", "c-1")
    again = _reply(client_with_error_mock, held_chat, "On it", "c-1")

    assert again.status_code == status.HTTP_200_OK
    assert again.json()["message"]["id"] == first.json()["message"]["id"]
    assert len(_replies(db, held_chat)) == 1
    reply_delivery.assert_awaited_once()


def test_two_replies_with_their_own_ids_are_both_sent(client_with_error_mock, db, held_chat, reply_delivery):
    _reply(client_with_error_mock, held_chat, "Same words", "c-1")
    _reply(client_with_error_mock, held_chat, "Same words", "c-2")

    assert len(_replies(db, held_chat)) == 2
    assert reply_delivery.await_count == 2


def test_the_same_reply_racing_itself_is_stored_once(client_with_error_mock, db, held_chat, reply_delivery):
    """Both attempts pass the lookup before either has stored it: the unique
    index turns the second away, and it answers with the first's row."""
    from app.services import agent_reply
    first = _reply(client_with_error_mock, held_chat, "On it", "c-1").json()["message"]
    real_stored = agent_reply._stored
    calls = {"n": 0}

    def stored_late(*args):
        """The racing attempt's lookup finds nothing yet"""
        calls["n"] += 1
        return None if calls["n"] == 1 else real_stored(*args)

    with patch.object(agent_reply, "_stored", side_effect=stored_late):
        again = _reply(client_with_error_mock, held_chat, "On it", "c-1")

    assert again.status_code == status.HTTP_200_OK
    assert again.json()["message"]["id"] == first["id"]
    assert len(_replies(db, held_chat)) == 1
    reply_delivery.assert_awaited_once()


@pytest.mark.parametrize("holder", ["nobody", "teammate"])
def test_only_the_person_handling_a_chat_can_reply(
    client_with_error_mock, db, create_chat_session, regular_user, reply_delivery, holder
):
    session = create_chat_session()
    session.user_id = regular_user.id if holder == "teammate" else None
    db.commit()

    response = _reply(client_with_error_mock, session)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["detail"] == "Only the person handling this chat can reply"
    assert _replies(db, session) == []
    reply_delivery.assert_not_awaited()


def test_a_closed_chat_takes_no_reply(client_with_error_mock, db, held_chat, reply_delivery):
    held_chat.status = SessionStatus.CLOSED
    db.commit()

    response = _reply(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_409_CONFLICT
    assert _replies(db, held_chat) == []
    reply_delivery.assert_not_awaited()


def test_a_reply_stored_before_the_chat_closed_still_answers_its_retry(
    client_with_error_mock, db, held_chat, reply_delivery
):
    """It did go: the retry says so rather than calling the chat closed."""
    first = _reply(client_with_error_mock, held_chat).json()["message"]
    held_chat.status = SessionStatus.CLOSED
    db.commit()

    again = _reply(client_with_error_mock, held_chat)

    assert again.status_code == status.HTTP_200_OK
    assert again.json()["message"]["id"] == first["id"]
    reply_delivery.assert_awaited_once()


@pytest.mark.parametrize("message,detail", [
    ("   ", "Write a reply or attach a file"),
    ("<script>alert(1)</script>", "Your message contains unsafe content and cannot be sent."),
])
def test_an_empty_or_unsafe_reply_is_refused(
    client_with_error_mock, db, held_chat, reply_delivery, message, detail
):
    response = _reply(client_with_error_mock, held_chat, message)

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert response.json()["detail"] == detail
    assert _replies(db, held_chat) == []
    reply_delivery.assert_not_awaited()


@pytest.mark.parametrize("body", [
    {"client_id": "x" * 65},
    {"message": "x" * 20_001},
    {"files": [{"content": "aGk=", "filename": "a.txt", "content_type": "text/plain", "size": 2}] * 4},
    {"files": [{"content": "A" * (14 * 1024 * 1024), "filename": "a.txt", "content_type": "text/plain", "size": 2}]},
])
def test_reply_input_is_bounded(client_with_error_mock, db, held_chat, reply_delivery, body):
    response = client_with_error_mock.post(
        f"/api/v1/session-to-agent/{held_chat.session_id}/messages",
        json={"message": "On it", "client_id": "c-1", **body})

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert _replies(db, held_chat) == []
    reply_delivery.assert_not_awaited()


def test_replying_in_another_organizations_chat_is_not_found(
    client_with_error_mock, db, held_chat, other_org_user, reply_delivery
):
    async def override_get_current_user():
        return other_org_user
    app.dependency_overrides[get_current_user] = override_get_current_user

    assert _reply(client_with_error_mock, held_chat).status_code == status.HTTP_404_NOT_FOUND
    assert _replies(db, held_chat) == []


def test_a_reply_that_cant_be_stored_is_not_sent(client_with_error_mock, db, held_chat, reply_delivery):
    with patch('app.services.agent_reply.ChatHistory', side_effect=RuntimeError("db down")):
        response = _reply(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.json()["detail"] == "Failed to send the reply"
    assert _replies(db, held_chat) == []
    reply_delivery.assert_not_awaited()


def test_a_reply_that_cant_be_delivered_is_stored_and_says_why(client_with_error_mock, db, held_chat):
    """Saved, so not "unsent": the failure is on the message, and in the answer."""
    from unittest.mock import AsyncMock
    from app.services.message_delivery import DeliveryResult
    held_chat.channel = "whatsapp"
    db.commit()
    failed = DeliveryResult(ok=False, reason="Outside the 24-hour window", can_template=True)
    with patch('app.services.agent_reply.deliver_to_customer', new=AsyncMock(return_value=failed)):
        response = _reply(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["can_template"] is True
    assert body["delivery_error"]
    assert body["message"]["attributes"]["delivery_status"] == "Outside the 24-hour window"
    [stored] = _replies(db, held_chat)
    assert stored.attributes["delivery_status"] == "Outside the 24-hour window"


def test_a_send_that_throws_is_recorded_as_not_delivered(client_with_error_mock, db, held_chat):
    from unittest.mock import AsyncMock
    with patch('app.services.agent_reply.deliver_to_customer', new=AsyncMock(side_effect=RuntimeError("timeout"))):
        response = _reply(client_with_error_mock, held_chat)

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["delivery_error"]
    [stored] = _replies(db, held_chat)
    assert stored.attributes["delivery_status"] == "The reply could not be sent."


FILE = {"content": "aGk=", "filename": "notes.txt", "content_type": "text/plain", "size": 2}


def _uploaded(name):
    return {"file_url": f"/uploads/{name}", "filename": name, "content_type": "text/plain", "size": 2}


def test_a_reply_with_files_stores_them_with_it(client_with_error_mock, db, held_chat, reply_delivery):
    from unittest.mock import AsyncMock
    with patch('app.services.message_files.FileUploadService.upload_file',
               new=AsyncMock(return_value=_uploaded("notes.txt"))):
        response = _reply(client_with_error_mock, held_chat, "", "c-f", files=[FILE])

    assert response.status_code == status.HTTP_200_OK
    [stored] = _replies(db, held_chat)
    assert [a.filename for a in stored.attachments] == ["notes.txt"]
    assert [a["filename"] for a in response.json()["message"]["attachments"]] == ["notes.txt"]
    assert [a["filename"] for a in reply_delivery.await_args.args[2]["attachments"]] == ["notes.txt"]


def test_a_file_that_isnt_allowed_refuses_the_reply_and_drops_what_was_uploaded(
    client_with_error_mock, db, held_chat, reply_delivery
):
    from unittest.mock import AsyncMock
    upload = AsyncMock(side_effect=[_uploaded("a.txt"), ValueError("File type not allowed")])
    with patch('app.services.message_files.FileUploadService.upload_file', new=upload), \
         patch('app.services.message_files.delete_upload', new=AsyncMock()) as delete:
        response = _reply(client_with_error_mock, held_chat, "Two files", files=[FILE, FILE])

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert response.json()["detail"] == "File type not allowed"
    assert _replies(db, held_chat) == []
    delete.assert_awaited_once_with("/uploads/a.txt")
    reply_delivery.assert_not_awaited()


def test_a_file_uploaded_first_goes_with_the_reply(client_with_error_mock, db, held_chat, reply_delivery):
    from unittest.mock import AsyncMock
    base = f"/api/v1/session-to-agent/{held_chat.session_id}/files"
    guide = b"%PDF-1.7" + b"\x00" * 32
    with patch('app.services.file_upload_service.upload_file_to_s3',
               new=AsyncMock(return_value="https://b.s3.amazonaws.com/chat_attachments/o/guide.pdf")), \
         patch('app.services.file_upload_service.settings', new=MagicMock(S3_FILE_STORAGE=True)):
        kept, removed = [client_with_error_mock.post(base, files={"file": ("guide.pdf", guide, "application/pdf")}).json()
                         for _ in range(2)]
        page = client_with_error_mock.post(base, files={"file": ("guide.pdf", b"<script>", "application/pdf")})
    assert page.status_code == 422
    with patch('app.services.held_uploads.delete_upload', new=AsyncMock()):
        assert client_with_error_mock.delete(f"{base}/{removed['id']}").status_code == 204

    response = _reply(client_with_error_mock, held_chat, "", files=[{"upload_id": kept["id"]}])

    assert response.status_code == status.HTTP_200_OK
    [stored] = _replies(db, held_chat)
    assert [a.id for a in stored.attachments] == [kept["id"]]
    assert [a["content_type"] for a in reply_delivery.await_args.args[2]["attachments"]] == ["application/pdf"]


@pytest.mark.parametrize("file", [{}, {"content": "aGk="}, {"upload_id": 0}, {"filename": "a", "content_type": "b"}])
def test_a_file_that_names_nothing_is_refused(client_with_error_mock, held_chat, file):
    assert _reply(client_with_error_mock, held_chat, "Look", files=[file]).status_code == 422


def test_a_retry_with_files_uploads_nothing_again(client_with_error_mock, db, held_chat, reply_delivery):
    from unittest.mock import AsyncMock
    upload = AsyncMock(return_value=_uploaded("notes.txt"))
    with patch('app.services.message_files.FileUploadService.upload_file', new=upload):
        _reply(client_with_error_mock, held_chat, "", "c-f", files=[FILE])
        _reply(client_with_error_mock, held_chat, "", "c-f", files=[FILE])

    assert upload.await_count == 1
    assert len(_replies(db, held_chat)) == 1


@pytest.mark.asyncio
async def test_the_chat_lists_each_reply_with_its_client_id(
    client_with_error_mock, db, held_chat, reply_delivery
):
    """A thread refetched while a reply is in flight is matched to it by this."""
    from app.repositories.chat import ChatRepository
    _reply(client_with_error_mock, held_chat, "On it", "c-1")

    chat = await ChatRepository(db).get_chat_detail(session_id=str(held_chat.session_id),
                                                    org_id=held_chat.organization_id)

    assert [m["client_id"] for m in chat["messages"] if m["client_id"]] == ["c-1"]
