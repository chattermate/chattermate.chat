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

The public endpoint Meta's callback page leaves a login's result at.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

import app.core.oauth_state as oauth_state
import app.main  # noqa: F401 — ensures routers are registered on the FastAPI app
from app.api.channels import meta_signup_results
from app.core.application import app
from app.core.config import settings
from app.services import meta_signup_relay as relay

URL = f"{settings.API_V1_STR}/channels/meta/signup-results"


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(oauth_state, "get_redis", lambda: None)
    oauth_state._fallback.clear()
    monkeypatch.setattr(meta_signup_results, "allow_request", lambda *args: True)
    yield
    oauth_state._fallback.clear()


@pytest.fixture
def client():
    # No sign-in: Meta's window has none
    return TestClient(app)


def post(client, state, body, content_type="text/plain;charset=UTF-8"):
    return client.post(f"{URL}/{state}", content=body, headers={"content-type": content_type})


def test_keeps_the_result_for_the_page_that_registered_it(client):
    state = str(uuid.uuid4())
    relay.register(state, "shop:1", back="https://x.myshopify.com/admin/apps/k/shopify/automations")
    response = post(client, state, '{"code": "CODE", "error": null}')
    assert response.status_code == 200
    assert response.json() == {"back": "https://x.myshopify.com/admin/apps/k/shopify/automations"}
    assert relay.take(state, "shop:1") == {"code": "CODE", "error": None}


def test_an_unregistered_login_gets_no_way_back(client):
    response = post(client, str(uuid.uuid4()), '{"code": "CODE"}')
    assert response.status_code == 200
    assert response.json() == {"back": None}


def test_json_content_type_works_too(client):
    assert post(client, str(uuid.uuid4()), '{"error": "Cancelled"}', "application/json").status_code == 200


@pytest.mark.parametrize("state", ["not-a-state", "ABCDEF00-0000-4000-8000-000000000000", "1" * 36])
def test_only_a_state_our_pages_make(client, state):
    assert post(client, state, '{"code": "CODE"}').status_code == 422


@pytest.mark.parametrize("body", ["", "{}", "not json", "[1]", '{"code": null, "error": null}',
                                  '{"code": "' + "x" * (relay.MAX_CODE_LENGTH + 1) + '"}',
                                  '{"error": "' + "x" * (relay.MAX_ERROR_LENGTH + 1) + '"}'])
def test_refuses_anything_but_a_result(client, body):
    assert post(client, str(uuid.uuid4()), body).status_code == 400


def test_rate_limited_per_address(client, monkeypatch):
    seen = []
    monkeypatch.setattr(meta_signup_results, "allow_request",
                        lambda key, limit, window: seen.append((key, limit, window)) or False)
    assert post(client, str(uuid.uuid4()), '{"code": "CODE"}').status_code == 429
    assert seen[0][0].startswith("meta_signup_result:")
    assert seen[0][1:] == (meta_signup_results.DELIVERIES_PER_MINUTE, 60)


@pytest.mark.parametrize("throwaway, limited", [(True, False), (False, True)])
def test_this_machine_is_limited_only_on_a_real_deployment(client, monkeypatch, throwaway, limited):
    monkeypatch.setattr(meta_signup_results, "allow_request", lambda *args: False)
    monkeypatch.setattr(meta_signup_results, "forwarded_client_ip", lambda request: "127.0.0.1")
    monkeypatch.setattr(meta_signup_results, "is_throwaway_environment", lambda: throwaway)
    status = post(client, str(uuid.uuid4()), '{"code": "CODE"}').status_code
    assert status == (429 if limited else 200)
