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

from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import settings
from app.core.oauth_redirect import (
    CANCELLED,
    FAILURE_REASONS,
    INTEGRATIONS_PATH,
    OAUTH_FAILED,
    integrations_redirect,
    oauth_failure_reason,
)


def _query(response):
    return parse_qs(urlparse(response.headers["location"]).query)


class TestOauthFailureReason:
    def test_access_denied_is_cancelled(self):
        assert oauth_failure_reason("access_denied") == CANCELLED

    @pytest.mark.parametrize("reason", sorted(FAILURE_REASONS))
    def test_a_known_reason_passes_through(self, reason):
        assert oauth_failure_reason(reason) == reason

    @pytest.mark.parametrize("raw", [
        None,
        "",
        "server_error",
        "invalid_scope",
        "Connection_refused_by_host",
        "x&status=success",
        "<script>alert(1)</script>",
    ])
    def test_anything_else_is_oauth_failed(self, raw):
        assert oauth_failure_reason(raw) == OAUTH_FAILED


class TestIntegrationsRedirect:
    def test_goes_to_the_integrations_page(self):
        response = integrations_redirect("success", "slack")
        location = response.headers["location"]
        assert location.startswith(f"{settings.FRONTEND_URL}{INTEGRATIONS_PATH}?")
        assert _query(response) == {"status": ["success"], "integration": ["slack"]}

    def test_success_carries_no_reason(self):
        assert "reason" not in _query(integrations_redirect("success", reason="anything"))

    def test_integration_is_optional(self):
        assert _query(integrations_redirect("success")) == {"status": ["success"]}

    @pytest.mark.parametrize("crafted", [
        "x&status=success",
        "x&status=success&integration=evil",
        "x#fragment",
        "x\r\nLocation: https://evil.example",
    ])
    def test_a_crafted_reason_cannot_add_or_override_query_keys(self, crafted):
        response = integrations_redirect("failure", "hubspot", crafted)
        assert _query(response) == {
            "status": ["failure"], "integration": ["hubspot"], "reason": [OAUTH_FAILED],
        }
        assert "#" not in response.headers["location"]

    def test_a_failure_always_carries_a_reason(self):
        assert _query(integrations_redirect("failure"))["reason"] == [OAUTH_FAILED]
