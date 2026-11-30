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

A visitor writing in a chat a human holds notifies that human (issue #543):
a later reply to a question, and a closed chat the visitor reopens.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.api import widget_chat
from app.core.security import create_conversation_token
from app.models.notification import Notification
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.chat import ChatRepository
from app.services import conversation_token, host_action_runtime, widget_reply
from tests.socket_db import serve_socket_db

BROWSER = "visitor-browser"


@pytest.fixture
def mock_sio():
    mock = MagicMock()
    mock.enter_room = AsyncMock()
    mock.emit = AsyncMock()
    mock.save_session = AsyncMock()
    mock.get_session = AsyncMock()
    return mock


@pytest.fixture
def held_chat(db, test_widget, test_customer, test_user) -> SessionToAgent:
    """A conversation test_user holds, where they last asked the visitor something."""
    session = SessionToAgent(
        session_id=uuid4(), customer_id=test_customer.id, agent_id=test_widget.agent_id,
        organization_id=test_widget.organization_id, user_id=test_user.id,
        status=SessionStatus.OPEN, conversation_key=BROWSER,
    )
    db.add(session)
    db.commit()
    chat_repo = ChatRepository(db)
    for kind, text, ago in (("user", "My order is late", 3), ("agent", "What's the order number?", 2)):
        chat_repo.create_message({
            "message": text, "message_type": kind, "session_id": str(session.session_id),
            "organization_id": str(test_widget.organization_id), "agent_id": str(test_widget.agent_id),
            "customer_id": str(test_customer.id), "user_id": str(test_user.id) if kind == "agent" else None,
            "created_at": datetime.now(timezone.utc) - timedelta(hours=ago),
        })
    return session


@pytest.fixture
def visitor(db, test_widget, test_ai_config, test_customer, mock_sio, monkeypatch):
    """The visitor's socket, connected to their conversation."""
    monkeypatch.setattr(widget_chat, "sio", mock_sio)
    monkeypatch.setattr(widget_reply, "sio", mock_sio)
    monkeypatch.setattr(host_action_runtime, "sio", mock_sio)
    serve_socket_db(monkeypatch, db)
    monkeypatch.setattr("app.repositories.widget.WidgetRepository.get_widget",
                        lambda self, widget_id: test_widget)
    ai_repo = MagicMock()
    ai_repo.get_active_config.return_value = test_ai_config
    monkeypatch.setattr(widget_chat, "AIConfigRepository", lambda db: ai_repo)

    async def connect():
        token = create_conversation_token(
            widget_id=str(test_widget.id), customer_id=str(test_customer.id), ckey=BROWSER)
        claims = conversation_token.claims_ignoring_expiry(token)
        monkeypatch.setattr(widget_chat, "authenticate_socket_conversation_token", AsyncMock(
            return_value=(str(test_widget.id), str(test_widget.organization_id), claims.get("sub"), token)))
        assert await widget_chat.widget_connect("visitor", {}, {})
        mock_sio.get_session.return_value = mock_sio.save_session.call_args[0][1]

    return connect


def _notifications(db, user):
    return db.query(Notification).filter(Notification.user_id == user.id).all()


@pytest.mark.asyncio
async def test_a_late_reply_in_a_held_chat_notifies_its_holder(db, visitor, held_chat, test_user):
    await visitor()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()) as push:
        await widget_chat.handle_widget_chat("visitor", {"message": "It's 1234"})

    [notification] = _notifications(db, test_user)
    assert notification.title == "New message"
    assert notification.notification_metadata["session_id"] == str(held_chat.session_id)
    push.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_closed_chat_the_visitor_reopens_notifies_its_holder(db, visitor, held_chat, test_user):
    await visitor()
    held_chat.status = SessionStatus.CLOSED
    db.commit()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()):
        await widget_chat.handle_widget_chat("visitor", {"message": "Me again"})

    db.refresh(held_chat)
    assert held_chat.status == SessionStatus.OPEN
    [notification] = _notifications(db, test_user)
    assert notification.title == "Chat reopened"


@pytest.mark.asyncio
async def test_a_message_in_a_chat_waiting_for_the_team_notifies_after_the_reply(
    db, visitor, held_chat, mock_sio, monkeypatch
):
    """Queued for the team, nobody on it: the visitor gets the holding reply
    first, then the team hears about the message."""
    held_chat.user_id = None
    held_chat.status = SessionStatus.TRANSFERRED
    db.commit()
    await visitor()
    order = []
    mock_sio.emit.side_effect = lambda event, *a, **k: order.append(event)
    notify = AsyncMock(side_effect=lambda *a, **k: order.append('notified'))
    monkeypatch.setattr(widget_chat, "notify_customer_message", notify)

    await widget_chat.handle_widget_chat("visitor", {"message": "Still waiting"})

    notify.assert_awaited_once()
    assert notify.await_args.args[2].message == "Still waiting"
    assert order.index('chat_response') < order.index('notified')


@pytest.fixture
def ai_answers_off(db, test_widget):
    from app.models.agent import Agent
    agent = db.query(Agent).filter(Agent.id == test_widget.agent_id).one()
    agent.ai_replies_enabled = False
    db.commit()


@pytest.fixture
def inbox_viewer(db, test_organization):
    """Someone who can open unassigned chats, with default notification settings."""
    from app.models.permission import Permission
    from app.models.role import Role
    from app.models.user import User
    permission = Permission(name="view_unassigned_chats")
    role = Role(name="Inbox", organization_id=test_organization.id, permissions=[permission])
    db.add_all([permission, role])
    db.commit()
    user = User(id=uuid4(), email="viewer@example.com", full_name="Viewer", hashed_password="x",
                is_active=True, organization_id=test_organization.id, role_id=role.id)
    db.add(user)
    db.commit()
    return user


@pytest.mark.asyncio
async def test_with_ai_answers_off_a_reopened_chat_nobody_held_notifies_the_team(
    db, visitor, held_chat, ai_answers_off, inbox_viewer
):
    """Closed while the AI answered it, reopened after AI answers were switched
    off: it now waits for the team, who hear "Chat reopened" (not the opt-in
    new-chat notice)."""
    await visitor()
    held_chat.user_id = None
    held_chat.handed_over_at = None
    held_chat.status = SessionStatus.CLOSED
    db.commit()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()):
        await widget_chat.handle_widget_chat("visitor", {"message": "Me again"})

    db.refresh(held_chat)
    assert held_chat.handed_over_at is not None
    assert [n.title for n in _notifications(db, inbox_viewer)] == ["Chat reopened"]


@pytest.mark.asyncio
async def test_with_ai_answers_off_a_reopened_held_chat_notifies_its_holder(
    db, visitor, held_chat, ai_answers_off, test_user
):
    await visitor()
    held_chat.status = SessionStatus.CLOSED
    db.commit()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()):
        await widget_chat.handle_widget_chat("visitor", {"message": "Me again"})

    assert [n.title for n in _notifications(db, test_user)] == ["Chat reopened"]


@pytest.mark.asyncio
async def test_with_ai_answers_off_a_new_chat_pages_the_team_by_default(
    db, visitor, test_widget, test_customer, ai_answers_off, inbox_viewer
):
    """No AI, so the chat is the team's from its first message: paged like a
    transfer (on by default), not only by the opt-in new-chat notice. A second
    line straight after is the same burst."""
    await visitor()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()) as push:
        await widget_chat.handle_widget_chat("visitor", {"message": "Hello?"})
        await widget_chat.handle_widget_chat("visitor", {"message": "Anyone there?"})

    assert [n.title for n in _notifications(db, inbox_viewer)] == ["Chat waiting for a human"]
    push.assert_awaited_once()


@pytest.mark.asyncio
async def test_with_ai_answers_off_whoever_got_new_chat_is_not_paged_again(
    db, visitor, ai_answers_off, inbox_viewer
):
    from app.models.notification_settings import UserNotificationSettings
    db.add(UserNotificationSettings(user_id=inbox_viewer.id, notify_new_chat=True))
    db.commit()
    await visitor()
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()):
        await widget_chat.handle_widget_chat("visitor", {"message": "Hello?"})

    assert [n.title for n in _notifications(db, inbox_viewer)] == ["New chat"]
