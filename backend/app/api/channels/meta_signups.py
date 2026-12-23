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

Meta logins kept on the server (see services/meta_signup_relay): the
dashboard registers one as it opens Meta's window and asks how it is going;
the callback page delivers its code from Meta's window, which has no sign-in,
and the server redeems it at once (services/meta_signup_finish).
"""

import json
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

# Registers the dashboard's finishers
import app.api.channels.meta_signup_finishers  # noqa: F401
from app.api.channels.accounts import get_org_account_or_404
from app.api.channels.meta import check_signup_access
from app.core.auth import get_current_organization, require_permissions
from app.core.config import is_throwaway_environment
from app.database import get_db
from app.models.organization import Organization
from app.models.schemas.channel import ChannelAccountOut, MessengerPageOut, SignupSessionIn, WhatsAppNumberOption
from app.models.user import User
from app.services import meta_signup_relay
from app.services.meta_signup_finish import finish, finisher_for
from app.services.public_rate_limit import allow_request
from app.utils.client_ip import forwarded_client_ip, is_loopback

router = APIRouter()

# A person signs in a few times at most; more is someone guessing
DELIVERIES_PER_MINUTE = 20
# The callback page asks every few seconds while the connection finishes
# (PROGRESS_POLL_MS in frontend/public/meta-oauth-callback.html)
PROGRESS_READS_PER_MINUTE = 60
STATE = Path(..., pattern=meta_signup_relay.STATE_PATTERN)


def _over_limit(request: Request, bucket: str = "meta_signup_result", per_minute: int = DELIVERIES_PER_MINUTE) -> bool:
    ip = forwarded_client_ip(request)
    # A test run signs in from this machine many times a minute (as the enterprise limiter allows)
    if is_throwaway_environment() and is_loopback(ip):
        return False
    return not allow_request(f"{bucket}:{ip}", per_minute, 60)


def _owner(organization: Organization) -> str:
    return f"org:{organization.id}"


def _person(organization: Organization, user: User) -> str:
    return f"org:{organization.id}:user:{user.id}"


class SignupResultIn(BaseModel):
    code: Optional[str] = Field(None, max_length=meta_signup_relay.MAX_CODE_LENGTH)
    error: Optional[str] = Field(None, max_length=meta_signup_relay.MAX_ERROR_LENGTH)


class SignupResultOut(BaseModel):
    # Where the login's page wants people sent back, when it said
    back: Optional[str] = None


class SignupProgressOut(BaseModel):
    """How far a login got, for the callback page: no account, only the channel,
    its status (as SignupStatusOut's) and why it failed."""
    status: str
    channel: Optional[str] = None
    error: Optional[str] = None


class SignupStartIn(BaseModel):
    channel: Literal["whatsapp", "messenger", "instagram"]
    redirect_uri: str = Field(..., max_length=500, pattern=meta_signup_relay.CALLBACK_PATTERN)
    # The account a reconnect must bring back
    account_id: Optional[UUID] = None
    # Another way through the channel's signup, from an extension, and its own choices
    variant: Optional[str] = Field(None, max_length=64)
    params: dict = Field(default_factory=dict)
    # The dashboard page to send someone back to from Meta's window
    path: Optional[str] = Field(None, max_length=200, pattern=r"^/[A-Za-z0-9/_-]*$")


class SignupStatusOut(BaseModel):
    """waiting (Meta's window is open), finishing, connected (with the account),
    failed (with why), pick_page (Messenger: the Pages to choose from) or
    pick_number (WhatsApp: the numbers to choose from, by pick_id)."""
    status: str
    account: Optional[ChannelAccountOut] = None
    error: Optional[str] = None
    pages: Optional[list[MessengerPageOut]] = None
    signup_token: Optional[str] = None
    unavailable_notice: Optional[str] = None
    pick_id: Optional[str] = None
    numbers: Optional[list[WhatsAppNumberOption]] = None


class LatestSignupOut(SignupStatusOut):
    """The person's last login and how it is going, for a page that kept nothing."""
    state: str
    channel: str
    account_id: Optional[UUID] = None
    redirect_uri: str


@router.post("/signup-results/{state}", response_model=SignupResultOut)
async def deliver_signup_result(request: Request, background: BackgroundTasks, state: str = STATE):
    """Keep a login's result and redeem its code for the page that started it.

    A POST with JSON sent as text/plain needs no CORS preflight, so the
    callback page can send it with keepalive and close at once."""
    if _over_limit(request):
        raise HTTPException(status_code=429, detail="Too many requests")
    try:
        result = SignupResultIn.model_validate(json.loads(await request.body() or b"{}"))
    except (ValueError, ValidationError):
        raise HTTPException(status_code=400, detail="Not a login result")
    if not result.code and not result.error:
        raise HTTPException(status_code=400, detail="Not a login result")
    back = meta_signup_relay.deliver(state, result.code, result.error)
    background.add_task(finish, state)
    return SignupResultOut(back=back)


@router.get("/signup-results/{state}", response_model=SignupProgressOut)
async def signup_progress(request: Request, state: str = STATE):
    """How far the login got, for the callback page left open on a phone: it
    shows the connection finishing, then how it ended. 404 when no page
    registered it (the page that started it finishes it then)."""
    if _over_limit(request, "meta_signup_progress", PROGRESS_READS_PER_MINUTE):
        raise HTTPException(status_code=429, detail="Too many requests")
    found = meta_signup_relay.progress(state)
    if found is None:
        raise HTTPException(status_code=404, detail="Not a login")
    finisher = finisher_for(found["finisher"] or "")
    return SignupProgressOut(status=found["status"], channel=finisher.channel if finisher else None,
                             error=found["error"])


@router.post("/signups/{state}", status_code=204)
async def start_signup(body: SignupStartIn, background: BackgroundTasks, state: str = STATE,
                       current_user: User = Depends(require_permissions("manage_organization")),
                       organization: Organization = Depends(get_current_organization),
                       db: Session = Depends(get_db)):
    """Meta's window is opening for this workspace: redeem its code here as
    soon as it comes back, whatever happens to the page meanwhile."""
    check_signup_access(body.channel, current_user)
    name = body.variant or body.channel
    finisher = finisher_for(name)
    if finisher is None or not finisher.dashboard or finisher.channel != body.channel:
        raise HTTPException(status_code=400, detail="Unknown way to connect")
    try:
        params = finisher.prepare(db, organization, body.params) if finisher.prepare else {}
    except ValidationError:
        raise HTTPException(status_code=422, detail="Not a choice this signup offers")
    if body.account_id:
        account = get_org_account_or_404(db, body.account_id, organization)
        if account.channel_type != body.channel:
            raise HTTPException(status_code=404, detail="Channel account not found")
        params.update(reconnect=account.external_account_id, reconnect_name=account.display_name,
                      account_id=str(account.id))
    params["redirect_uri"] = body.redirect_uri
    if not meta_signup_relay.register(state, _owner(organization), finisher=name, organization_id=str(organization.id),
                                      params=params, back=body.path, person=_person(organization, current_user)):
        raise HTTPException(status_code=409, detail="That signup can't be kept")
    # Meta's window may have come back before this
    background.add_task(finish, state)


@router.post("/signups/{state}/session", status_code=204)
def remember_signup_session(body: SignupSessionIn, state: str = STATE,
                            _user: User = Depends(require_permissions("manage_organization")),
                            organization: Organization = Depends(get_current_organization)):
    """Meta's window named the WhatsApp account and number it set up: finish with those."""
    meta_signup_relay.remember_session(state, _owner(organization), body.model_dump(exclude_defaults=True))


# Before /signups/{state}, which would take "latest" for a state
@router.get("/signups/latest", response_model=LatestSignupOut)
def latest_signup(current_user: User = Depends(require_permissions("manage_organization")),
                  organization: Organization = Depends(get_current_organization)):
    """This person's last one-click login, while it is kept and its end unseen."""
    state = meta_signup_relay.latest(_person(organization, current_user), _owner(organization))
    login = meta_signup_relay.login_for(state) if state else None
    found = meta_signup_relay.status(state, _owner(organization)) if login else None
    finisher = finisher_for(login["finisher"]) if login else None
    if not found or not finisher:
        raise HTTPException(status_code=404, detail="No signup to finish")
    params = login.get("params") or {}
    return LatestSignupOut(**found, state=state, channel=finisher.channel,
                           account_id=params.get("account_id"), redirect_uri=params.get("redirect_uri") or "")


@router.delete("/signups/{state}", status_code=204)
def forget_signup(state: str = STATE, current_user: User = Depends(require_permissions("manage_organization")),
                  organization: Organization = Depends(get_current_organization)):
    """The page has shown how the login went."""
    meta_signup_relay.forget(_person(organization, current_user), state)


@router.get("/signups/{state}", response_model=SignupStatusOut)
def signup_status(background: BackgroundTasks, state: str = STATE,
                  _user: User = Depends(require_permissions("manage_organization")),
                  organization: Organization = Depends(get_current_organization)):
    """How this workspace's login is going."""
    found = meta_signup_relay.status(state, _owner(organization))
    if found is None:
        raise HTTPException(status_code=404, detail="That signup isn't known here")
    if found["status"] == meta_signup_relay.FINISHING:
        # Nothing while its finish runs; a finish lost on the way runs again once its claim lapses
        background.add_task(finish, state)
    return found
