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
Every ticket raised in one conversation, for the inbox's side panel.
"""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import tickets as api
from app.database import get_db
from app.models.customer import Customer
from app.models.organization import Organization
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.models.ticket import Ticket
from app.services.ticket import TicketService


@pytest.fixture
def client(db, test_user, monkeypatch):
    monkeypatch.setattr(api, "check_ticketing_access", lambda *_: None)
    app = FastAPI()
    app.include_router(api.router, prefix="/tickets")
    app.dependency_overrides[api.view_tickets] = lambda: test_user
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def _chat(db, organization_id):
    customer = Customer(email=f"{uuid4().hex}@noemail.com", organization_id=organization_id)
    db.add(customer)
    db.flush()
    chat = SessionToAgent(session_id=uuid4(), organization_id=organization_id, customer_id=customer.id,
                          status=SessionStatus.OPEN)
    db.add(chat)
    db.commit()
    return chat


def _ticket(db, chat, title):
    ticket, _ = TicketService(db).create_ticket(organization_id=chat.organization_id, title=title,
                                                session_id=chat.session_id)
    db.commit()
    return ticket


def test_newest_first(client, db, test_user):
    chat = _chat(db, test_user.organization_id)
    assert client.get(f"/tickets/in-session/{chat.session_id}").json() == []
    _ticket(db, chat, "First"), _ticket(db, chat, "Second")
    _ticket(db, _chat(db, test_user.organization_id), "Elsewhere")
    assert [t["title"] for t in client.get(f"/tickets/in-session/{chat.session_id}").json()] == ["Second", "First"]


def test_not_another_organizations(client, db):
    other = Organization(name="Other", domain="other.example", timezone="UTC")
    db.add(other)
    db.commit()
    chat = _chat(db, other.id)
    _ticket(db, chat, "Theirs")
    assert db.query(Ticket).count() == 1
    assert client.get(f"/tickets/in-session/{chat.session_id}").json() == []
