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

A chat the AI handed over itself keeps its answers until a person takes it.
"""
from uuid import uuid4

import pytest

from app.core.config import settings
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services.waiting_for_team import ai_answers_while_waiting, person_has_it_now


@pytest.fixture
def waiting(db, test_organization, test_agent, test_customer) -> SessionToAgent:
    session = SessionToAgent(session_id=uuid4(), agent_id=test_agent.id, customer_id=test_customer.id,
                             organization_id=test_organization.id, status=SessionStatus.OPEN)
    db.add(session)
    db.commit()
    SessionToAgentRepository(db).update_session(
        session.session_id, {"status": "TRANSFERRED", "group_id": None, "ai_answers_while_waiting": True})
    return session


def test_it_answers_while_nobody_has_the_chat(db, waiting):
    assert ai_answers_while_waiting(waiting) is True
    assert person_has_it_now(db, str(waiting.session_id)) is False


def test_it_can_be_switched_off(waiting, monkeypatch):
    monkeypatch.setattr(settings, "AGENT_ANSWER_WHILE_WAITING", False)
    assert ai_answers_while_waiting(waiting) is False


def test_a_queued_chat_the_ai_did_not_hand_over_stays_quiet(waiting):
    waiting.ai_answers_while_waiting = False
    assert ai_answers_while_waiting(waiting) is False


def test_once_a_person_took_it_the_ai_stays_out_even_back_in_the_queue(db, waiting, test_user):
    SessionToAgentRepository(db).takeover_session(str(waiting.session_id), str(test_user.id))
    assert person_has_it_now(db, waiting.session_id) is True

    waiting.user_id = None
    waiting.status = SessionStatus.TRANSFERRED
    db.commit()
    assert ai_answers_while_waiting(waiting) is False


@pytest.mark.parametrize("ends_the_wait", ["release_to_ai", "close_session"])
def test_the_wait_ends_with_the_chat_handed_back_or_closed(db, waiting, ends_the_wait):
    getattr(SessionToAgentRepository(db), ends_the_wait)(waiting.session_id)
    db.refresh(waiting)
    assert waiting.ai_answers_while_waiting is False
