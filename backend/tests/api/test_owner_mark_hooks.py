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

The core reports the dashboard's network and each new widget visitor to the
enterprise owner marks, and never fails a request over them.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import widget as widget_router
from app.database import get_db
from app.models.customer import Customer
from app.services import owner_marks

IP = "203.0.113.7"


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def hook(module, name):
        return lambda db, *args: seen.append((name, *args))
    monkeypatch.setattr(owner_marks, "enterprise_hook", hook)
    return seen


@pytest.fixture
def client(db) -> TestClient:
    app = FastAPI()
    app.include_router(widget_router.router, prefix="/api/v1/widgets")

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_a_new_widget_visitor_is_reported_with_their_ip(client, db, calls, test_widget):
    response = client.get(f"/api/v1/widgets/{test_widget.id}", headers={"X-Forwarded-For": IP})
    assert response.status_code == 200, response.text
    [(name, org_id, customer_id, ip)] = calls
    assert (name, org_id, ip) == ("note_visitor", test_widget.organization_id, IP)
    assert db.get(Customer, customer_id).organization_id == test_widget.organization_id


def test_a_returning_visitor_is_not_reported_again(client, calls, test_widget):
    token = client.get(f"/api/v1/widgets/{test_widget.id}").json()["token"]
    calls.clear()
    response = client.get(f"/api/v1/widgets/{test_widget.id}", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    assert calls == []


def test_a_failing_hook_never_fails_the_widget(client, monkeypatch, test_widget):
    def broken(db, *args):
        raise RuntimeError("boom")
    monkeypatch.setattr(owner_marks, "enterprise_hook", lambda module, name: broken)
    response = client.get(f"/api/v1/widgets/{test_widget.id}")
    assert response.status_code == 200, response.text


def test_without_the_enterprise_module_nothing_happens(monkeypatch, db):
    monkeypatch.setattr(owner_marks, "enterprise_hook", lambda module, name: None)
    owner_marks.note_visitor(db, None, None, IP)  # no error
