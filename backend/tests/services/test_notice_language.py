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

Our automatic messages in the customer's language: the hook an installed provider
fills, and every place that sends one through it.
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.services import notice_language
from app.services.agent_close import close_by_agent, closing_message
from app.services.human_routing import HUMAN_ONLY_ACK, notify_customer
from app.services.message_delivery import DeliveryResult


def _spanish(db, session_id, words):
    return f'ES: {words}'


@pytest.fixture
def chat(db, test_agent, test_customer, test_organization, test_user) -> SessionToAgent:
    session = SessionToAgent(
        session_id=uuid4(), agent_id=test_agent.id, customer_id=test_customer.id,
        organization_id=test_organization.id, user_id=test_user.id, status=SessionStatus.OPEN,
        channel='whatsapp', assigned_at=datetime.now(timezone.utc))
    db.add(session)
    db.commit()
    return session


def _stored(db, chat):
    return [row.message for row in db.query(ChatHistory).filter(ChatHistory.session_id == chat.session_id)]


class TestHook:
    def test_english_without_a_provider(self, db, monkeypatch):
        monkeypatch.setattr(notice_language, '_installed_translator', None)
        assert notice_language.in_customer_language(db, uuid4(), 'Hello') == 'Hello'

    def test_the_providers_words(self, db):
        assert notice_language.in_customer_language(db, uuid4(), 'Hello', _spanish) == 'ES: Hello'

    @pytest.mark.parametrize('nothing', [None, ''])
    def test_no_words_keeps_the_english(self, db, nothing):
        assert notice_language.in_customer_language(db, uuid4(), 'Hello', lambda *_: nothing) == 'Hello'

    def test_a_failed_lookup_keeps_the_english_and_the_session(self, db):
        def fails(session, *_):
            session.execute(text('SELECT * FROM no_such_table'))

        assert notice_language.in_customer_language(db, uuid4(), 'Hello', fails) == 'Hello'
        assert db.execute(text('SELECT 1')).scalar() == 1


class TestSent:
    @pytest.fixture(autouse=True)
    def translated(self, monkeypatch):
        monkeypatch.setattr(notice_language, '_installed_translator', _spanish)

    @pytest.mark.asyncio
    async def test_a_notice_is_stored_and_delivered_in_their_language(self, db, chat):
        deliver = AsyncMock(return_value=DeliveryResult(ok=True))
        with patch('app.services.human_routing.deliver_to_customer', new=deliver):
            await notify_customer(db, chat, HUMAN_ONLY_ACK)

        assert _stored(db, chat) == [f'ES: {HUMAN_ONLY_ACK}']
        assert deliver.await_args.args[2]['message'] == f'ES: {HUMAN_ONLY_ACK}'

    @pytest.mark.asyncio
    async def test_the_closing_message_too(self, db, chat):
        with (patch('app.services.agent_close.deliver_to_customer',
                    new=AsyncMock(return_value=DeliveryResult(ok=True))),
              patch('app.services.agent_close.emit_to_org_inbox', new=AsyncMock())):
            closed = await close_by_agent(db, chat.session_id, chat.user_id)

        assert closed.message == f'ES: {closing_message(False)}'
        assert db.get(SessionToAgent, chat.session_id).status == SessionStatus.CLOSED
