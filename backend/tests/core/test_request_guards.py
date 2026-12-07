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

A NUL byte in the path or a query parameter is refused with a 400 before any route runs.
The nightly API fuzz found GET /api/v1/chats/recent?user_name=...%00... failing
the database query as a 500. These run against the real wired app.
"""

import pytest
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — the middleware is wired on import
from app.core.application import app
from app.core.config import settings
from app.core.request_guards import NUL_IN_URL, query_has_nul


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


class TestQueryHasNul:
    @pytest.mark.parametrize("query", [b"user_name=a%00b", b"q=%00", b"a=1&b=x%00", b"x=\x00"])
    def test_finds_a_nul_byte(self, query):
        assert query_has_nul(query)

    @pytest.mark.parametrize("query", [b"", b"user_name=Ana", b"q=%2500", b"q=caf%C3%A9", b"q=100%25"])
    def test_lets_everything_else_through(self, query):
        assert not query_has_nul(query)


class TestRejectNulQuery:
    def test_recent_chats_with_a_nul_in_a_filter_is_a_400(self, client):
        response = client.get(f"{settings.API_V1_STR}/chats/recent", params={"user_name": "a\x00b"})

        assert response.status_code == 400
        assert response.json() == {"detail": NUL_IN_URL}

    def test_the_same_request_without_it_reaches_the_route(self, client):
        response = client.get(f"{settings.API_V1_STR}/chats/recent", params={"user_name": "ab"})

        # Unauthenticated, so the route itself refuses it: the guard let it pass
        assert response.status_code in (401, 403)

    def test_a_nul_in_a_path_parameter_is_a_400(self, client):
        response = client.get(f"{settings.API_V1_STR}/agent/abc%00def")

        assert response.status_code == 400
        assert response.json() == {"detail": NUL_IN_URL}

    def test_the_400_carries_cors_headers_for_an_allowed_origin(self, client):
        origin = settings.FRONTEND_URL.rstrip("/")
        response = client.get(f"{settings.API_V1_STR}/chats/recent?q=%00", headers={"Origin": origin})

        assert response.status_code == 400
        assert response.headers.get("access-control-allow-origin") == origin
