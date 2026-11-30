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

A customer's message in a chat the team holds (or that waits for the team)
notifies them, once per burst; a closed chat the customer reopens always does.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.models.notification import Notification
from app.models.notification_settings import UserNotificationSettings
from app.models.session_to_agent import SessionStatus
from app.models.user import User, UserGroup
from app.repositories.chat import ChatRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services.chat_notifications import MESSAGE_BURST_WINDOW, notify_customer_message


@pytest.fixture
def teammate(db, test_organization, test_role) -> User:
    user = User(
        id=uuid4(),
        email="teammate@example.com",
        full_name="Teammate",
        hashed_password="hashed_password",
        is_active=True,
        organization_id=test_organization.id,
        role_id=test_role.id,
    )
    db.add(user)
    db.commit()
    return user


def _session(db, test_organization, test_agent, test_customer, **fields):
    session = SessionToAgentRepository(db).create_session(
        session_id=uuid4(),
        agent_id=test_agent.id,
        customer_id=test_customer.id,
        organization_id=test_organization.id,
    )
    for key, value in fields.items():
        setattr(session, key, value)
    db.commit()
    return session


def _message(db, session, message_type="user", created_at=None):
    data = {
        "message": "Any news?",
        "message_type": message_type,
        "session_id": str(session.session_id),
        "organization_id": str(session.organization_id),
        "agent_id": str(session.agent_id),
        "customer_id": str(session.customer_id),
    }
    if created_at is not None:
        data["created_at"] = created_at
    return ChatRepository(db).create_message(data)


async def _notify(db, session, message, reopened=False):
    with patch("app.services.notifications.send_fcm_notification", new=AsyncMock()) as push:
        await notify_customer_message(db, session, message, reopened=reopened)
    return push


def _notified(db, user):
    return db.query(Notification).filter(Notification.user_id == user.id).all()


@pytest.mark.asyncio
async def test_reply_in_an_assigned_chat_notifies_its_holder(
    db, test_organization, test_agent, test_customer, test_user, teammate
):
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    _message(db, session, "agent", created_at=datetime.now(timezone.utc) - timedelta(hours=2))

    push = await _notify(db, session, _message(db, session))

    [notification] = _notified(db, test_user)
    assert notification.title == "New message"
    assert notification.notification_metadata == {
        "session_id": str(session.session_id), "event": "notify_new_message"}
    # Who wrote is named; what they wrote never leaves for the push service
    assert test_customer.full_name in notification.message
    assert "Any news?" not in notification.message
    push.assert_awaited_once()
    assert _notified(db, teammate) == []


@pytest.mark.asyncio
async def test_a_burst_of_lines_notifies_once(
    db, test_organization, test_agent, test_customer, test_user
):
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    now = datetime.now(timezone.utc)
    _message(db, session, "agent", created_at=now - timedelta(minutes=3))
    first = _message(db, session, created_at=now - timedelta(minutes=2))
    await _notify(db, session, first)
    second = _message(db, session, created_at=now - timedelta(minutes=1))
    await _notify(db, session, second)

    assert len(_notified(db, test_user)) == 1


@pytest.mark.asyncio
async def test_holding_replies_between_lines_do_not_page_again(
    db, test_organization, test_agent, test_customer, test_user
):
    """A chat waiting for a human gets the AI's holding line after each message;
    that is no answer, so the lines are still one burst."""
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    now = datetime.now(timezone.utc)
    await _notify(db, session, _message(db, session, created_at=now - timedelta(minutes=2)))
    _message(db, session, "bot", created_at=now - timedelta(minutes=1))
    await _notify(db, session, _message(db, session, created_at=now))

    assert len(_notified(db, test_user)) == 1


@pytest.mark.asyncio
async def test_a_teammate_reply_starts_a_new_burst(
    db, test_organization, test_agent, test_customer, test_user
):
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    now = datetime.now(timezone.utc)
    await _notify(db, session, _message(db, session, created_at=now - timedelta(minutes=2)))
    _message(db, session, "agent", created_at=now - timedelta(minutes=1))
    await _notify(db, session, _message(db, session, created_at=now))

    assert len(_notified(db, test_user)) == 2


@pytest.mark.asyncio
async def test_a_reply_after_a_quiet_spell_notifies_again(
    db, test_organization, test_agent, test_customer, test_user
):
    """Asked a question, the customer answers much later: still a ping, even
    though their own last line was the latest message."""
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    now = datetime.now(timezone.utc)
    _message(db, session, created_at=now - MESSAGE_BURST_WINDOW - timedelta(minutes=1))

    await _notify(db, session, _message(db, session, created_at=now))

    assert len(_notified(db, test_user)) == 1


@pytest.mark.asyncio
async def test_a_waiting_chat_notifies_its_group(
    db, test_organization, test_agent, test_customer, test_user, teammate
):
    group = UserGroup(name="Support", organization_id=test_organization.id)
    group.users = [teammate]
    db.add(group)
    db.commit()
    session = _session(db, test_organization, test_agent, test_customer,
                       status=SessionStatus.TRANSFERRED, group_id=group.id)

    await _notify(db, session, _message(db, session))

    assert len(_notified(db, teammate)) == 1
    assert _notified(db, test_user) == []


@pytest.mark.asyncio
async def test_a_chat_the_ai_is_answering_notifies_nobody(
    db, test_organization, test_agent, test_customer, test_user
):
    session = _session(db, test_organization, test_agent, test_customer)

    await _notify(db, session, _message(db, session))

    assert db.query(Notification).count() == 0


@pytest.mark.asyncio
async def test_a_reopened_chat_always_notifies(
    db, test_organization, test_agent, test_customer, test_user
):
    """Reopening is news even straight after the customer's last line."""
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    now = datetime.now(timezone.utc)
    _message(db, session, created_at=now - timedelta(seconds=30))

    await _notify(db, session, _message(db, session, created_at=now), reopened=True)

    [notification] = _notified(db, test_user)
    assert notification.title == "Chat reopened"


@pytest.mark.asyncio
async def test_muting_new_messages_is_respected(
    db, test_organization, test_agent, test_customer, test_user
):
    db.add(UserNotificationSettings(user_id=test_user.id, notify_new_message=False))
    db.commit()
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)

    await _notify(db, session, _message(db, session))

    assert _notified(db, test_user) == []


@pytest.mark.asyncio
async def test_a_failure_never_raises(db, test_organization, test_agent, test_customer, test_user):
    session = _session(db, test_organization, test_agent, test_customer, user_id=test_user.id)
    message = _message(db, session)
    with patch("app.services.chat_notifications.notify_chat_event", side_effect=RuntimeError("down")):
        await notify_customer_message(db, session, message)
