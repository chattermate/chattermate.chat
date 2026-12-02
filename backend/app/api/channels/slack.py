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

import secrets
from urllib.parse import urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.channels.accounts import get_org_account_or_404, to_account_out
from app.channels.slack import DM_THREADS_SETTING, SLACK_API_BASE, slack_api
from app.core.auth import get_current_organization, require_permissions
from app.core.config import settings
from app.core.oauth_state import pop_state, store_state
from app.database import get_db
from app.models.channels import ChannelAccount, ChannelType
from app.models.organization import Organization
from app.models.schemas.channel import ChannelAccountOut, SlackSettingsRequest
from app.models.user import User
from app.repositories.channels import ChannelAccountRepository
from app.services.channel_access import channels_allowed
from app.services.channel_agent_defaults import assign_sole_agent
from app.core.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)

# Bot scopes for the customer-chat use case. Keep this minimal — the
# Marketplace review asks us to justify each one, and once listed the app can
# only use approved scopes:
#   app_mentions:read  receive app_mention, so the agent answers when @mentioned
#   chat:write         post the reply and the "typing…" placeholder
#   im:history         receive message.im, so the agent answers DMs
#   users:read         users.info, so a customer shows as a name not a raw U0… id
OAUTH_SCOPES = "app_mentions:read,chat:write,im:history,users:read"

def _redirect_uri() -> str:
    return f"{settings.BACKEND_URL.rstrip('/')}{settings.API_V1_STR}/channels/slack/callback"


def _settings_redirect(status: str, reason: str = None) -> RedirectResponse:
    params = {"status": status, "integration": "slack"}
    if reason:
        params["reason"] = reason
    return RedirectResponse(f"{settings.FRONTEND_URL}/settings/integrations?{urlencode(params)}")


@router.get("/install")
async def install_slack(
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
):
    """Start the Slack OAuth install: redirect the browser to Slack's consent
    page with a CSRF state bound to the organization."""
    if not settings.SLACK_CLIENT_ID or not settings.SLACK_CLIENT_SECRET:
        raise HTTPException(status_code=400, detail="Slack app credentials are not configured")
    state = secrets.token_urlsafe(24)
    store_state("slack", state, str(organization.id))
    params = urlencode({
        "client_id": settings.SLACK_CLIENT_ID,
        "scope": OAUTH_SCOPES,
        "redirect_uri": _redirect_uri(),
        "state": state,
    })
    return RedirectResponse(f"https://slack.com/oauth/v2/authorize?{params}")


@router.get("/callback")
async def slack_oauth_callback(
    code: str = None,
    state: str = None,
    error: str = None,
    db: Session = Depends(get_db),
):
    """Complete the OAuth install: exchange the code, store the workspace as a
    channel account, and bounce back to the settings page."""
    if error:
        return _settings_redirect("failure", "cancelled" if error == "access_denied" else error)
    org_id = pop_state("slack", state or "")
    if org_id is None or not code:
        return _settings_redirect("failure", "invalid_state")

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(f"{SLACK_API_BASE}/oauth.v2.access", data={
            "client_id": settings.SLACK_CLIENT_ID,
            "client_secret": settings.SLACK_CLIENT_SECRET,
            "code": code,
            "redirect_uri": _redirect_uri(),
        })
    data = response.json()
    if not data.get("ok"):
        logger.error(f"Slack OAuth exchange failed: {data.get('error')}")
        return _settings_redirect("failure", str(data.get("error", "oauth_failed")))

    team = data.get("team") or {}
    team_id = team.get("id", "")
    repo = ChannelAccountRepository(db)
    existing = repo.get_by_external_id(ChannelType.SLACK.value, team_id)
    credentials = {
        "access_token": data.get("access_token"),
        "bot_user_id": data.get("bot_user_id"),
    }
    if existing is not None:
        if str(existing.organization_id) != org_id:
            return _settings_redirect("failure", "workspace_connected_elsewhere")
        repo.update_credentials(existing, credentials)
        account = repo.set_active(existing, True)
    else:
        if not channels_allowed(db, UUID(org_id)):
            await _revoke(data.get("access_token"))
            return _settings_redirect("failure", "plan_required")
        account = repo.create_account(
            organization_id=UUID(org_id),
            channel_type=ChannelType.SLACK.value,
            external_account_id=team_id,
            credentials=credentials,
            display_name=team.get("name", team_id),
        )
    assign_sole_agent(db, account)
    logger.info(f"Connected Slack workspace {team.get('name')} for org {org_id}")
    return _settings_redirect("success")


async def _revoke(token: str | None) -> None:
    """Best-effort: tell Slack to invalidate a bot token we are dropping."""
    if not token:
        return
    try:
        await slack_api("auth.revoke", token, {}, form=True)
    except Exception as e:
        logger.warning(f"Slack auth.revoke failed, carrying on: {e}")


async def _revoke_token(repo: ChannelAccountRepository, account: ChannelAccount) -> None:
    """Revoke a stored token before the account goes.

    Never blocks the disconnect — an already-revoked token, an undecryptable
    blob, or an unreachable Slack must still leave the workspace disconnected
    on our side.
    """
    try:
        token = repo.get_credentials(account).get("access_token")
    except Exception as e:
        logger.warning(f"Slack token unreadable, disconnecting anyway: {e}")
        return
    await _revoke(token)


def _get_slack_account_or_404(db: Session, account_id: UUID, organization: Organization) -> ChannelAccount:
    account = get_org_account_or_404(db, account_id, organization)
    if account.channel_type != ChannelType.SLACK.value:
        raise HTTPException(status_code=404, detail="Channel account not found")
    return account


@router.patch("/{account_id}/settings", response_model=ChannelAccountOut)
async def update_slack_settings(
    account_id: UUID,
    request: SlackSettingsRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Change how the workspace's DMs are grouped into conversations. Applies
    to messages from now on; open conversations keep their current keying."""
    account = _get_slack_account_or_404(db, account_id, organization)
    try:
        account = ChannelAccountRepository(db).update_settings(
            account, {DM_THREADS_SETTING: request.dm_threads})
    except Exception:
        raise HTTPException(status_code=500, detail="Could not save Slack settings")
    return to_account_out(db, account)


@router.delete("/{account_id}")
async def disconnect_slack(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    account = _get_slack_account_or_404(db, account_id, organization)
    repo = ChannelAccountRepository(db)
    await _revoke_token(repo, account)
    repo.delete(account)
    return {"status": "disconnected"}
