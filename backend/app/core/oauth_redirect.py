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

# Where the OAuth install callbacks (Jira, CRMs, Slack) send the browser back to:
# the dashboard's integrations page, with ?status= and an optional ?reason= the
# page turns into a toast.
#
# A reason is always one of a fixed set. Provider error codes and exception text
# come from outside, so they are never echoed into the URL.

from typing import Optional
from urllib.parse import urlencode

from fastapi.responses import RedirectResponse

from app.core.config import settings

INTEGRATIONS_PATH = "/settings/integrations"

CANCELLED = "cancelled"
OAUTH_FAILED = "oauth_failed"

# Provider error codes that mean the user said no on the consent page.
_CANCEL_ERRORS = frozenset({"access_denied"})

FAILURE_REASONS = frozenset({
    CANCELLED,
    OAUTH_FAILED,
    "invalid_state",
    "plan_required",
    "account_connected_elsewhere",
    "workspace_connected_elsewhere",
})


def oauth_failure_reason(reason: Optional[str]) -> str:
    """Map any failure reason to one the integrations page knows.

    access_denied means the user cancelled; a known reason passes through;
    anything else (no reason, another provider code, an exception message) is
    oauth_failed.
    """
    if reason in _CANCEL_ERRORS:
        return CANCELLED
    if reason in FAILURE_REASONS:
        return reason
    return OAUTH_FAILED


def integrations_redirect(status: str, integration: Optional[str] = None,
                          reason: Optional[str] = None) -> RedirectResponse:
    """Redirect to the integrations page. A failure always carries a reason from
    the fixed set; the query is urlencoded so no value can add or override keys."""
    params = {"status": status}
    if integration:
        params["integration"] = integration
    if status == "failure":
        params["reason"] = oauth_failure_reason(reason)
    return RedirectResponse(
        f"{settings.FRONTEND_URL}{INTEGRATIONS_PATH}?{urlencode(params)}")
