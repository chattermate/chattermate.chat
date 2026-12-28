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

"""POST /generate-token for people the business knows by its own id."""
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import token as token_api
from app.database import get_db
from app.models.customer import Customer
from app.repositories.customer import CustomerRepository
from app.services import conversation_token
from app.services.widget_identity import can_act_as, may_stand_for

app = FastAPI()
app.include_router(token_api.router, prefix="/api/v1")


@pytest.fixture
def sessions(monkeypatch):
    """What is registered in Redis: whose session, and its token's id."""
    registered = {}

    def store(jti, ttl, email=None, widget_id=None):
        registered[(email, widget_id)] = jti
        return True

    monkeypatch.setattr(conversation_token, "_store_token_in_redis", store)
    monkeypatch.setattr(token_api, "get_existing_valid_token_jti",
                        lambda owner, widget_id, customer_id: registered.get((owner, widget_id)))
    return registered


@pytest.fixture
def generate(db, sessions, test_widget, test_organization, monkeypatch):
    monkeypatch.setattr(token_api.WidgetAppRepository, "validate_api_key",
                        lambda self, key: SimpleNamespace(organization_id=test_organization.id))
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    def call(**body):
        return client.post("/api/v1/generate-token", headers={"Authorization": "Bearer key"},
                           json={"widget_id": str(test_widget.id), **body})

    yield call
    app.dependency_overrides.clear()


def _claims(response):
    assert response.status_code == 201, response.text
    return conversation_token.jwt.decode(
        response.json()["data"]["token"], conversation_token.CONVERSATION_SECRET_KEY,
        algorithms=[conversation_token.ALGORITHM])


def test_the_token_names_the_person_by_id_and_makes_up_no_email(generate):
    claims = _claims(generate(external_id="42", customer_name="Mei Chen"))

    assert claims["external_id"] == "42"
    assert claims["customer_name"] == "Mei Chen"
    assert "customer_email" not in claims
    assert conversation_token.is_identified(claims)
    assert conversation_token.conversation_scope(claims) == conversation_token.VERIFIED_SCOPE


def test_the_next_token_is_for_the_same_person_and_session(generate):
    first, second = _claims(generate(external_id="42")), _claims(generate(external_id="42"))

    assert second["customer_id"] == first["customer_id"]
    assert second["jti"] == first["jti"]


def test_two_people_without_an_email_never_share_a_session(generate):
    first, second = _claims(generate(external_id="42")), _claims(generate(external_id="43"))

    assert first["customer_id"] != second["customer_id"]
    assert first["jti"] != second["jti"]


def test_a_number_is_taken_as_its_digits(generate):
    assert _claims(generate(external_id=42))["external_id"] == "42"


def test_the_token_never_carries_an_email_that_is_someone_elses(generate):
    _claims(generate(external_id="42", customer_email="shared@example.com"))
    claims = _claims(generate(external_id="43", customer_email="shared@example.com"))

    assert "customer_email" not in claims


def test_an_email_alone_works_as_before(generate):
    claims = _claims(generate(customer_email="mei@example.com"))

    assert claims["customer_email"] == "mei@example.com"
    assert "external_id" not in claims


def test_nobody_named_is_someone_new_each_time(generate, db):
    first, second = _claims(generate()), _claims(generate())

    assert first["customer_id"] != second["customer_id"]
    assert db.query(Customer).filter(Customer.is_authenticated.is_(True)).count() == 0


def test_a_token_naming_nobody_never_reaches_someone_signed_in_later(generate, db):
    """The visitor may type any address, so it only ever stands for their own chats."""
    claims = _claims(generate())
    scope = conversation_token.conversation_scope(claims)
    visitor = db.get(Customer, UUID(claims["customer_id"]))
    assert can_act_as(db, visitor, scope)
    CustomerRepository(db).update_contact(visitor.id, email="mei@example.com")

    signed_in = _claims(generate(external_id="42", customer_email="mei@example.com"))

    assert signed_in["customer_id"] == claims["customer_id"]
    assert not conversation_token.is_verified_scope(scope)
    assert not may_stand_for(visitor, scope)
    assert may_stand_for(visitor, conversation_token.conversation_scope(signed_in))


def test_a_renewed_token_naming_nobody_keeps_its_chats(generate):
    claims = _claims(generate())

    renewed, _, _ = conversation_token.rotate(claims)

    payload = conversation_token.jwt.decode(
        renewed, conversation_token.CONVERSATION_SECRET_KEY, algorithms=[conversation_token.ALGORITHM])
    assert conversation_token.conversation_scope(payload) == conversation_token.conversation_scope(claims)


@pytest.mark.parametrize("external_id", ["", " ", " 42", "42 ", "4\n2", "x" * 256, True, 4.2, ["42"], {"id": "42"}])
def test_an_unusable_id_is_refused(generate, external_id):
    assert generate(external_id=external_id).status_code == 422


def test_a_renewed_token_keeps_the_id(generate):
    claims = _claims(generate(external_id="42"))

    renewed, _, _ = conversation_token.rotate(claims)

    payload = conversation_token.jwt.decode(
        renewed, conversation_token.CONVERSATION_SECRET_KEY, algorithms=[conversation_token.ALGORITHM])
    assert payload["external_id"] == "42"
    assert payload["customer_id"] == claims["customer_id"]
