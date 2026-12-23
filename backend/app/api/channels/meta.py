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

import asyncio
import json
import secrets
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.channels.accounts import delete_account_or_500, get_org_account_or_404, to_account_out
from app.channels.instagram import PAGE_ID_SETTING
from app.channels.meta_base import (
    DIALOG_BASE,
    debug_token,
    exchange_for_long_lived_token,
    exchange_instagram_code,
    granted_target_ids,
    exchange_instagram_long_lived,
    exchange_signup_code,
    graph_get,
    graph_detail,
    graph_list_all,
    instagram_token_payload,
    register_phone_number,
    subscribe_app,
    subscribe_instagram_app,
    GRAPH_INSTAGRAM_BASE,
)
from app.api.channels.whatsapp_signup_assets import SeveralNumbers, pick_signup_number, signup_account_numbers
from app.channels.whatsapp_send_problems import SendProblem, graph_error_code, problem_from_health
from app.services.channel_access import check_channel_access
from app.services.channel_agent_defaults import assign_default_agent
from app.services.channel_limits import check_account_quota
from app.services.channel_send_problems import record_send_problem
from app.services.whatsapp_number_status import read_number_fields, refresh_number_status
from app.services import meta_signup_relay as relay
from app.services import whatsapp_number_pick as number_pick
from app.services.meta_signup_log import logged
from app.services.meta_own_app import (
    APP_SECRET_KEY,
    AppCheckUnavailable,
    AppSecretMismatch,
    AppSecretRequired,
    OwnApp,
    TokenRefused,
    leave_own_app,
    own_app_token,
    resolve_own_app,
    sync_own_app,
)
from app.core.security import decrypt_api_key, encrypt_api_key
from app.core.auth import (
    get_current_organization,
    require_permissions,
)
from app.core.config import settings
from app.core.error_handlers import ClientSafeHTTPException
from app.database import get_db
from app.models.channels import ChannelAccount, ChannelType
from app.models.organization import Organization
from app.models.schemas.channel import (
    ChannelAccountOut,
    EmbeddedSignupConfigOut,
    EmbeddedSignupRequest,
    WhatsAppConnectRequest,
    WhatsAppNumberPickRequest,
    MessengerConnectRequest,
    MessengerSignupConnectRequest,
    MessengerSignupPagesOut,
    MessengerSignupRequest,
    MessengerPageOut,
    InstagramConnectRequest,
    InstagramLoginRequest,
)
from app.models.user import User
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import META_LOGIN_SETTING, PHONE_APP_SETTING, is_on_phone_app, is_signed_in_on_phone
from app.core.logger import get_logger

router = APIRouter()

CODE_REFUSED = "That sign-in expired or was already used. Run the setup again."
# The connector the dashboard's ordinary WhatsApp signup picks numbers with (services/whatsapp_number_pick)
PICK_CONNECTOR = ChannelType.WHATSAPP.value
logger = get_logger(__name__)

def _whatsapp_display_name(profile: dict, phone_number_id: str) -> str:
    """How a connected number is labelled in the UI, from its Graph profile."""
    return (f"{profile.get('verified_name', 'WhatsApp')} "
            f"({profile.get('display_phone_number', phone_number_id)})")


async def _page_name(page_id: str, access_token: str) -> str:
    """The Page's name for the UI label, falling back to its id.

    Reading it needs pages_read_engagement, which messaging does not require —
    so a token without it still connects and simply shows the id.
    """
    ok, data = await graph_get(page_id, access_token, params={"fields": "name"})
    if not ok or not data.get("name"):
        logger.info(f"No name for page {page_id} (pages_read_engagement not granted); "
                    f"labelling with the id")
        return page_id
    return data["name"]


def _generate_verification_pin() -> str:
    """A fresh two-step-verification PIN for a number we register.

    The customer never types it — it exists only so the number can be
    registered — so it is random rather than chosen, and kept for re-registers.
    """
    return f"{secrets.randbelow(1_000_000):06d}"


def _stored_pin(db: Session, account) -> str | None:
    """The PIN we registered this number with before, if any."""
    if account is None:
        return None
    return ChannelAccountRepository(db).get_credentials(account).get("verification_pin")


# Channels that can be onboarded through a Meta login popup, each with the Meta
# configuration that drives it. WhatsApp and Messenger run Facebook logins;
# Instagram runs Instagram Login, which needs no Facebook Page at all.
SIGNUP_CHANNELS = (
    ChannelType.WHATSAPP.value,
    ChannelType.MESSENGER.value,
    ChannelType.INSTAGRAM.value,
)

# Webhook fields a Page must subscribe our app to for Messenger to work.
MESSENGER_SUBSCRIBED_FIELDS = "messages,messaging_postbacks"


def _signup_config_id(channel: str) -> str:
    """The Facebook Login-for-Business configuration that onboards this channel,
    read at call time so a settings override (tests, reloads) is always seen.

    Instagram Login has no configuration — it is gated on its own app id.
    """
    return {
        ChannelType.WHATSAPP.value: settings.META_CONFIG_ID,
        ChannelType.MESSENGER.value: settings.META_MESSENGER_CONFIG_ID,
    }.get(channel, "")


def _signup_app_id(channel: str) -> str:
    """The app the login popup authenticates against. Instagram Login uses the
    Instagram app; the Facebook flows use the Meta app."""
    if channel == ChannelType.INSTAGRAM.value:
        return settings.INSTAGRAM_APP_ID
    return settings.META_APP_ID


def _signup_available(channel: str) -> bool:
    """Whether this deployment can offer the login flow for this channel.

    Onboarding happens under *our* app, so without its credentials it
    structurally cannot work — a self-hoster has none and gets the manual
    credentials form instead. That is the whole gate: like every other
    integration, signup is not restricted by plan.
    """
    if channel == ChannelType.INSTAGRAM.value:
        return bool(settings.INSTAGRAM_APP_ID and settings.INSTAGRAM_APP_SECRET)
    return bool(_signup_config_id(channel))


def _allowlist_for(channel: str) -> str:
    """The email allowlist that gates one-click signup for this channel: its
    own list when one is set, else the shared one."""
    if channel == ChannelType.INSTAGRAM.value and settings.INSTAGRAM_SIGNUP_ALLOWED_EMAILS.strip():
        return settings.INSTAGRAM_SIGNUP_ALLOWED_EMAILS
    return settings.SIGNUP_ALLOWED_EMAILS


def _signup_allowed_for(user: User, channel: str) -> bool:
    """Whether this account may use one-click signup for this channel.

    An empty allowlist means everyone, which is the end state. While the Meta
    app is in App Review the login only succeeds for people with a role on that
    app, so the allowlist keeps the button off everyone it would only fail for.
    Read at call time so the list can be changed without a code deploy.
    """
    allowed = {email.strip().lower()
               for email in _allowlist_for(channel).split(",")
               if email.strip()}
    return not allowed or (user.email or "").strip().lower() in allowed


def check_signup_access(channel: str, user: User) -> None:
    if not _signup_available(channel):
        raise HTTPException(
            status_code=403,
            detail="Signup is not configured on this deployment for this channel. "
                   "Connect with credentials instead.",
        )
    # Separate from the deployment gate so the reason is honest: the flow exists
    # here, this account just isn't one of the ones it is open to yet.
    if not _signup_allowed_for(user, channel):
        raise HTTPException(
            status_code=403,
            detail="One-click connect is limited to selected accounts on this "
                   "deployment. Connect with credentials instead.",
        )


# The signup code is single-use and lives ~10 minutes; the sealed page list it
# produces should not outlive it, so a stale one fails cleanly with a retry.
SIGNUP_TOKEN_TTL_SECONDS = 600
# 500 Pages; an agency ceiling, not a limit a real customer reaches.
PAGE_LIST_MAX_PAGES = 5
# What the picker needs from each Page, its token included
SIGNUP_PAGE_FIELDS = "id,name,access_token"
# The login grant a Page needs to be offered: without it the Page can't message
PAGE_GRANT_SCOPE = "pages_messaging"
# Granted Pages fetched one by one when me/accounts leaves them out
GRANTED_PAGE_FETCH_LIMIT = 50
# How many of those fetches run at once, to stay clear of Meta's rate limit
GRANTED_PAGE_FETCH_CONCURRENCY = 5
# Graph codes for a Page the person may not read: 100 "does not exist / missing
# permission", 10 and 200 permission errors
PAGE_ROLE_REFUSED_CODES = frozenset({10, 100, 200})


def _seal_signup_pages(organization_id, pages: list[dict], login: dict | None = None) -> str:
    """Carry a signup's Page tokens through the picker without the browser ever
    holding them in the clear, with who logged in (`login`).

    The tokens go back to the client as ciphertext only we can open, so step 2
    needs no server-side session — which matters because the two requests are
    not guaranteed to hit the same worker. Binding the org and an expiry inside
    means a leaked blob cannot be replayed by another tenant, or after the
    signup's own code would already have died.
    """
    payload = {
        "org": str(organization_id),
        "exp": int(time.time()) + SIGNUP_TOKEN_TTL_SECONDS,
        "pages": pages,
        "login": login,
    }
    return encrypt_api_key(json.dumps(payload))


def _open_signup_pages(signup_token: str, organization: Organization) -> tuple[list[dict], dict | None]:
    """The sealed page list and login, or 400 if it is forged, expired or another org's.

    One generic message across every reject path, so it is not an oracle for
    which check tripped.
    """
    invalid = HTTPException(status_code=400,
                            detail="That signup has expired — please connect again")
    try:
        # decrypt raises ValueError on a bad token; json.loads raises
        # JSONDecodeError, a ValueError subclass — one except covers both.
        payload = json.loads(decrypt_api_key(signup_token))
    except ValueError:
        raise invalid
    if not isinstance(payload, dict) or payload.get("org") != str(organization.id):
        raise invalid
    if float(payload.get("exp", 0)) <= time.time():
        raise invalid
    pages = payload.get("pages")
    if not isinstance(pages, list):
        raise invalid
    return pages, payload.get("login")


async def _list_manageable_pages(user_token: str, fields: str) -> list[dict]:
    """The Pages this signup granted us, each with its own Page access token."""
    ok, data = await graph_list_all(
        "me/accounts", user_token, {"fields": fields, "limit": 100},
        max_pages=PAGE_LIST_MAX_PAGES)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail=graph_detail(data, "Could not list your Facebook Pages"))
    return data


async def _token_info(user_token: str) -> dict:
    """What Meta says about a signup's token; empty when it can't be read."""
    ok, info = await debug_token(user_token)
    if not ok:
        logger.warning(f"Could not read the signup's token: {graph_detail(info, 'no detail')}")
        return {}
    return info


def _meta_login(user_id, logged_in_at: int) -> dict | None:
    """The person behind a login, as the account's META_LOGIN_SETTING."""
    return {"user_id": str(user_id), "at": logged_in_at} if user_id else None


async def _granted_page(page_id: str, user_token: str, limit: asyncio.Semaphore) -> dict | bool:
    """The Page with its token; True when Meta refused it for want of a Page
    role (a lasting answer to show the customer); False for any other failure,
    such as a timeout or rate limit, which isn't worth explaining."""
    async with limit:
        ok, page = await graph_get(page_id, user_token, params={"fields": SIGNUP_PAGE_FIELDS})
    if ok and page.get("id") and page.get("access_token"):
        return page
    logger.warning(f"Could not read granted Page {page_id}: {graph_detail(page, 'no Page token')}")
    error = page.get("error") if isinstance(page.get("error"), dict) else {}
    # Granted with no Page role, or no access_token in the answer: either way
    # Meta won't give this person a token for it
    return ok or error.get("code") in PAGE_ROLE_REFUSED_CODES


def _no_page_role_message(page_ids: list[str]) -> str:
    """Why a Page ticked in Meta's popup can't be connected, and the fix: the
    business-portfolio login when it's set up, else a Page role."""
    one = len(page_ids) == 1
    shared = (f"Page {page_ids[0]} was shared, but your Facebook account has no role on it."
              if one else
              f"Pages {', '.join(page_ids)} were shared, but your Facebook account has no role on them.")
    if settings.META_MESSENGER_BUSINESS_CONFIG_ID:
        return f"{shared} Connect through your business portfolio instead."
    return (f"{shared} Assign yourself to {'it' if one else 'them'} in Meta Business Settings "
            "→ Accounts → Pages, then connect again.")


async def _signup_pages(user_token: str, token_info: dict) -> tuple[list[dict], list[str]]:
    """Every Page this signup granted us, each with its own Page access token,
    and the granted Page ids Meta wouldn't give a token for.

    me/accounts lists only Pages the person has a role on directly. A Page a
    business portfolio owns, managed through the portfolio, is granted in the
    popup but missing there, so the granted ids are read from the token and
    each missing Page is fetched by id. Meta refuses that when the person has
    no role on the Page itself (seen 2026-11-23 on a portfolio-owned Page), so
    those ids come back to explain the gap.
    """
    pages = await _list_manageable_pages(user_token, SIGNUP_PAGE_FIELDS)
    listed = {str(p.get("id")) for p in pages}
    missing = [i for i in granted_target_ids(token_info, PAGE_GRANT_SCOPE) if i not in listed]
    if len(missing) > GRANTED_PAGE_FETCH_LIMIT:
        logger.warning(f"Signup granted {len(missing)} unlisted Pages; offering the first "
                       f"{GRANTED_PAGE_FETCH_LIMIT}")
    limit = asyncio.Semaphore(GRANTED_PAGE_FETCH_CONCURRENCY)
    tried = missing[:GRANTED_PAGE_FETCH_LIMIT]
    fetched = await asyncio.gather(*(_granted_page(page_id, user_token, limit) for page_id in tried))
    unavailable = [page_id for page_id, page in zip(tried, fetched) if page is True]
    return pages + [page for page in fetched if isinstance(page, dict)], unavailable


async def _signup_user_token(request: MessengerSignupRequest) -> str:
    """Trade a Facebook Login-for-Business code for a long-lived user token.

    Page tokens inherit the user token's lifetime, so it is extended first
    (best-effort; a failure only risks earlier expiry). Instagram does not come
    through here — Instagram Login is its own OAuth against its own host.
    """
    ok, data = await exchange_signup_code(request.code, redirect_uri=request.redirect_uri)
    user_token = data.get("access_token") if ok else None
    if not user_token:
        # As signup_access_token: Meta's own words are for the log
        logger.warning(f"Meta login code refused: {graph_detail(data, 'no reason given')}")
        raise HTTPException(status_code=400, detail=CODE_REFUSED)

    ok, extended = await exchange_for_long_lived_token(user_token)
    if ok and extended.get("access_token"):
        return extended["access_token"]
    logger.warning("Could not extend the signup token; page tokens may expire early")
    return user_token


def _upsert_account(db: Session, organization: Organization, channel_type: str,
                    external_account_id: str, credentials: dict, display_name: str,
                    forget: tuple = (), login: dict | None = None, default_agent: bool = True):
    """Create the account or refresh credentials on reconnect (same org only).
    `forget` names stored credentials that no longer apply (an app secret,
    once the account is connected through ChatterMate's own app). `login` is
    who connected it, when Meta's login says (see META_LOGIN_SETTING).
    `default_agent`: the organization's default agent (else its oldest) answers it straight away."""
    repo = ChannelAccountRepository(db)
    existing = repo.get_by_external_id(channel_type, external_account_id)
    if existing is not None:
        if existing.organization_id != organization.id:
            raise HTTPException(status_code=409,
                                detail="This account is already connected to another organization")
        # Merge rather than replace: a reconnect that omits an optional field
        # must not silently drop it. Someone reconnecting without re-entering
        # their WABA id would otherwise lose template management, and the
        # signup PIN cannot be read back from Meta at all.
        merged = {**repo.get_credentials(existing),
                  **{k: v for k, v in credentials.items() if v is not None}}
        for key in forget:
            merged.pop(key, None)
        # Before the credentials: a removal of the old login that arrives in
        # between must already see this one is newer
        repo.set_meta_login(existing, login)
        repo.update_credentials(existing, merged)
        account = repo.set_active(existing, True)
    else:
        check_channel_access(db, organization.id)
        check_account_quota(db, organization.id, channel_type)
        account = repo.create_account(
            organization_id=organization.id,
            channel_type=channel_type,
            external_account_id=external_account_id,
            credentials=credentials,
            display_name=display_name,
            settings={META_LOGIN_SETTING: login} if login else None,
        )
    if default_agent:
        assign_default_agent(db, account)
    return account


def _previous_account(db: Session, organization: Organization, channel_type: str, external_account_id: str):
    """This organization's earlier connection of the account, if any (another
    organization's is a 409, before anything is asked of Meta)."""
    previous = ChannelAccountRepository(db).get_by_external_id(channel_type, external_account_id)
    if previous is not None and previous.organization_id != organization.id:
        raise HTTPException(status_code=409, detail="This account is already connected to another organization")
    return previous


def _own_app_credentials(own: OwnApp | None) -> dict:
    return {APP_SECRET_KEY: own.secret} if own else {}


async def _own_app(access_token: str, secret: str | None) -> OwnApp | None:
    """resolve_own_app, with its failures as answers the form can show."""
    try:
        return await resolve_own_app(access_token, secret)
    except AppSecretRequired:
        raise HTTPException(status_code=400, detail=(
            "Enter your Meta app's secret, from App settings → Basic. Meta signs incoming "
            "messages with it, so without it they can't reach ChatterMate.")) from None
    except AppSecretMismatch:
        raise HTTPException(status_code=400, detail=(
            "That app secret is not the one for the Meta app this token comes from. "
            "Copy it from your app's App settings → Basic.")) from None
    except TokenRefused as e:
        raise HTTPException(status_code=400, detail=(
            f"That token is not valid, generate a fresh one ({e})" if str(e)
            else "That token is not valid, generate a fresh one")) from None
    except AppCheckUnavailable as e:
        raise ClientSafeHTTPException(
            status_code=502, detail=f"Could not check the app secret with Meta, try again ({e})") from e


@router.get("/embedded-signup-config", response_model=EmbeddedSignupConfigOut)
async def get_embedded_signup_config(
    channel: str = ChannelType.WHATSAPP.value,
    current_user: User = Depends(require_permissions("manage_organization")),
):
    """What the connect UI needs to decide between a Meta login flow and the
    manual credentials form, for the given channel. The app id is returned here
    rather than baked into the frontend build, so a self-hoster can point at
    their own app. A disabled channel returns no ids, so one channel's config
    never leaks on another's request."""
    if channel not in SIGNUP_CHANNELS:
        raise HTTPException(status_code=404, detail="No signup flow for this channel")
    # Both halves of the same gate the connect endpoints enforce, so an account
    # outside the allowlist is shown the manual form rather than a button that
    # would 403 on click.
    enabled = _signup_available(channel) and _signup_allowed_for(current_user, channel)
    return EmbeddedSignupConfigOut(
        enabled=enabled,
        # Instagram Login has no configuration id, only an app id.
        config_id=(_signup_config_id(channel) or None) if enabled else None,
        business_config_id=(settings.META_MESSENGER_BUSINESS_CONFIG_ID or None)
        if enabled and channel == ChannelType.MESSENGER.value else None,
        app_id=_signup_app_id(channel) if enabled else None,
        graph_version=settings.META_GRAPH_VERSION,
        dialog_base=DIALOG_BASE,
    )


@router.post("/whatsapp", response_model=ChannelAccountOut)
async def connect_whatsapp(
    request: WhatsAppConnectRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect a WhatsApp Cloud API number with manual credentials
    (phone_number_id + permanent token from the customer's own Meta app)."""
    ok, data = await graph_get(request.phone_number_id, request.access_token,
                               params={"fields": "display_phone_number,verified_name"})
    if not ok:
        raise HTTPException(status_code=400,
                            detail=f"Could not verify WhatsApp credentials: {data.get('error', {}).get('message', 'invalid token or phone_number_id')}")

    previous = _previous_account(db, organization, ChannelType.WHATSAPP.value, request.phone_number_id)
    own = await _own_app(request.access_token, request.app_secret)
    previous_token = own_app_token(previous)

    display = request.display_name or _whatsapp_display_name(data, request.phone_number_id)
    account = _upsert_account(
        db, organization, ChannelType.WHATSAPP.value,
        external_account_id=request.phone_number_id,
        credentials={"access_token": request.access_token, "waba_id": request.waba_id,
                     **_own_app_credentials(own)},
        display_name=display,
        forget=() if own else (APP_SECRET_KEY,),
    )
    # Route WABA events to our webhook (best-effort; needs the WABA id)
    if request.waba_id:
        if not await subscribe_app(request.waba_id, request.access_token):
            logger.warning(f"WABA subscribe failed for {request.waba_id}; webhook may need manual subscription")
    await sync_own_app(db, account, own, request.access_token, previous_token)
    await refresh_number_status(db, account, force=True)
    return to_account_out(db, account)


async def complete_whatsapp_signup(db: Session, organization: Organization, request: EmbeddedSignupRequest, *,
                                   pick_as: str = PICK_CONNECTOR, pick_params: dict | None = None) -> ChannelAccount:
    """Finish an Embedded Signup for an organization: trade the code for the
    customer's business token, register the number and connect it. Shared by
    the dashboard's connect and other places a customer signs up from (the
    Shopify app); who may do it is the caller's check. Raises HTTPException
    with the customer's reason, or NumberChoice when the person must choose
    the number (`pick_as` names the connector that then connects it, with
    `pick_params`).
    """
    if request.phone_number_id:
        check_number_may_connect(db, organization, request.phone_number_id)
    access_token = await signup_access_token(request.code, request.redirect_uri)
    # The browser's ids prove nothing (any org could claim another's number):
    # they must be among the numbers this signup's token can read
    try:
        waba_id, profile = pick_signup_number(
            await signup_account_numbers(access_token, request.waba_id), request.phone_number_id,
            lambda number: number_taken(db, number))
    except SeveralNumbers as several:
        raise await number_pick.offer(db, organization, access_token, several.found, connector=pick_as,
                                      params={"display_name": request.display_name, **(pick_params or {})})
    previous = check_number_may_connect(db, organization, str(profile["id"]))
    return await register_signup_number(db, organization, access_token, waba_id, profile, previous,
                                        display_name=request.display_name)


async def register_signup_number(db: Session, organization: Organization, access_token: str, waba_id: str,
                                 profile: dict, previous: ChannelAccount | None, *,
                                 display_name: str | None = None) -> ChannelAccount:
    """Register a number its signup's token was shown to own, and connect it.
    `previous` is its earlier connection (check_number_may_connect's answer)."""
    phone_number_id = str(profile["id"])
    # A number that is also on the owner's phone stays registered there:
    # registering it here would sign their app out
    if previous is not None and is_signed_in_on_phone(previous):
        return await connect_signup_number(db, organization, access_token, waba_id, profile,
                                           display_name=display_name)

    # A number from Embedded Signup is attached to the WABA but cannot send
    # until it is registered for Cloud API use. A number we registered before
    # already has our PIN, and Meta refuses any other one.
    pin = _stored_pin(db, previous) or _generate_verification_pin()
    registered, register_data = await register_phone_number(
        phone_number_id, access_token, pin)
    refused = None if registered else SendProblem(
        error=graph_detail(register_data, "Meta did not say why"), code=graph_error_code(register_data))
    # Only keep the PIN we actually set on the number. Storing one from a failed
    # register would overwrite a working PIN with a value Meta never accepted —
    # and Meta cannot read it back, so the real one would be unrecoverable.
    account = await connect_signup_number(
        db, organization, access_token, waba_id, profile, display_name=display_name,
        pin=pin if registered else None, refused=refused)
    if registered and is_on_phone_app(account):
        # It left the phone, and is only ours now
        ChannelAccountRepository(db).update_settings(account, {}, remove=(PHONE_APP_SETTING,))
    return account


async def _connect_dashboard_pick(db: Session, organization: Organization, access_token: str, waba_id: str,
                                  number: dict, params: dict) -> ChannelAccount:
    previous = check_number_may_connect(db, organization, str(number["id"]))
    return await register_signup_number(db, organization, access_token, waba_id, number, previous,
                                        display_name=params.get("display_name"))


number_pick.register_connector(PICK_CONNECTOR, _connect_dashboard_pick)


def number_taken(db: Session, number: dict) -> bool:
    """Whether the number is connected to any workspace: never the new one a signup set up."""
    return ChannelAccountRepository(db).get_by_external_id(ChannelType.WHATSAPP.value, str(number.get("id"))) is not None


def number_connected_here(db: Session, organization: Organization, number: dict) -> bool:
    """Whether this organization already has that number connected."""
    account = ChannelAccountRepository(db).get_by_external_id(ChannelType.WHATSAPP.value, str(number.get("id")))
    return account is not None and account.organization_id == organization.id


def check_number_may_connect(db: Session, organization: Organization, phone_number_id: str) -> ChannelAccount | None:
    """Refuse a number this organization can't connect, before anything that
    can't be undone is asked of Meta. Returns its earlier connection, if any."""
    previous = _previous_account(db, organization, ChannelType.WHATSAPP.value, phone_number_id)
    if previous is None:
        check_channel_access(db, organization.id)
        check_account_quota(db, organization.id, ChannelType.WHATSAPP.value)
    return previous


async def signup_access_token(code: str, redirect_uri: str | None = None) -> str:
    """The customer's business token, from the code Meta's signup gave them.
    `redirect_uri` is the callback the signup ran with, if it ran in our own
    popup rather than through the JS SDK: the code is bound to it. A code the
    server holds a token for (meta_signup_relay.hold_token) is that token."""
    held = relay.held_token(code)
    if held:
        return held
    ok, data = await exchange_signup_code(code, redirect_uri=redirect_uri)
    access_token = data.get("access_token") if ok else None
    if not access_token:
        # The code is short-lived (~10 minutes) and single-use, so a stale or
        # replayed one lands here rather than on a Graph error later. Meta's
        # own words ("This authorization code has been used") are for the log
        logger.warning(f"Meta signup code refused: {graph_detail(data, 'no reason given')}")
        raise HTTPException(status_code=400, detail=CODE_REFUSED)

    return access_token


async def connect_signup_number(db: Session, organization: Organization, access_token: str, waba_id: str,
                                number: dict, *, display_name: str | None = None, pin: str | None = None,
                                refused: SendProblem | None = None,
                                default_agent: bool = True) -> ChannelAccount:
    """Connect a number its signup's token was shown to own. `number` is its
    Graph profile, `pin` the one it was just registered with, and `refused`
    why Meta wouldn't register it."""
    phone_number_id = str(number["id"])
    previous = _previous_account(db, organization, ChannelType.WHATSAPP.value, phone_number_id)
    number_fields, send_problem = None, refused
    if refused is None:
        # Registered is not the same as able to send: Meta also blocks numbers
        # whose WhatsApp account or business has a problem (billing, a lock).
        # The same read says what the number can do (a test number, a name in review)
        number_fields = await read_number_fields(phone_number_id, access_token)
        send_problem = problem_from_health((number_fields or {}).get("health_status"))
    if send_problem:
        logger.warning(
            f"Phone {phone_number_id} cannot send after signup: "
            f"{send_problem.code} {send_problem.error}")

    credentials = {"access_token": access_token, "waba_id": waba_id}
    if pin:
        credentials["verification_pin"] = pin

    # Connected from the customer's own app before: its token is the one that
    # can hand the number's webhooks back
    previous_token = own_app_token(previous)
    account = _upsert_account(
        db, organization, ChannelType.WHATSAPP.value,
        external_account_id=phone_number_id,
        credentials=credentials,
        display_name=display_name or _whatsapp_display_name(
            number, phone_number_id),
        forget=(APP_SECRET_KEY,),
        default_agent=default_agent,
    )
    # Connected but unable to send: keep Meta's reason on the account so the
    # dashboard says so, instead of showing a healthy number whose replies fail
    record_send_problem(db, account, send_problem)
    if number_fields:
        ChannelAccountRepository(db).set_number_status(account, number_fields)
    if not await subscribe_app(waba_id, access_token):
        logger.warning(f"WABA subscribe failed for {waba_id} after Embedded Signup")
    await sync_own_app(db, account, None, access_token, previous_token)
    return account


@router.post("/whatsapp/embedded-signup", response_model=ChannelAccountOut)
async def connect_whatsapp_embedded_signup(
    request: EmbeddedSignupRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Finish an Embedded Signup flow: trade the code for the customer's
    business token and connect the number it created.

    Only the way the credentials are obtained differs from connect_whatsapp —
    everything after that is the same upsert and webhook subscribe.
    """
    check_signup_access(ChannelType.WHATSAPP.value, current_user)
    async with logged(organization.id, ChannelType.WHATSAPP.value, "dashboard"):
        account = await complete_whatsapp_signup(db, organization, request)
    return to_account_out(db, account)


@router.post("/whatsapp/signup/number", response_model=ChannelAccountOut)
async def connect_picked_whatsapp_number(
    request: WhatsAppNumberPickRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect the number the person chose from their signup's numbers (see
    services/whatsapp_number_pick). The id is a selector into the list the
    server read itself, so no number outside the signup can be connected."""
    check_signup_access(ChannelType.WHATSAPP.value, current_user)
    async with logged(organization.id, ChannelType.WHATSAPP.value, "dashboard:pick"):
        taken = await number_pick.take(db, organization, request.pick_id, request.phone_number_id)
    out = to_account_out(db, taken.account)
    if taken.state:
        relay.settle_choice(taken.state, {"status": relay.CONNECTED, "account": out.model_dump(mode="json")},
                            number_pick.PICK_NUMBER)
    return out


@router.post("/messenger", response_model=ChannelAccountOut)
async def connect_messenger(
    request: MessengerConnectRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect a Facebook Page for Messenger with a page access token."""
    # The app first: Meta only lets the app that issued a token inspect it, so
    # a token from the customer's own app is inspected as that app.
    own = await _own_app(request.page_access_token, request.app_secret)
    # Inspect the token rather than reading the Page node: `me?fields=id,name`
    # needs pages_read_engagement, which a messaging token has no reason to
    # carry — it would reject a token that sends perfectly well.
    ok, info = await debug_token(request.page_access_token,
                                 app_id=own.app_id if own else None,
                                 app_secret=own.secret if own else None)
    if not ok or not info.get("is_valid"):
        raise HTTPException(status_code=400, detail=graph_detail(
            info, "That token is not valid — generate a fresh Page access token"))
    if info.get("type") != "PAGE":
        raise HTTPException(status_code=400, detail=(
            f"That is a {str(info.get('type', 'user')).lower()} access token, not a Page "
            f"access token. In the Meta app dashboard go to Messenger → Settings and "
            f"click Generate on the row for your Page."))
    if str(info.get("profile_id")) != request.page_id:
        raise HTTPException(status_code=400, detail=(
            f"That token is for Page {info.get('profile_id')}, not the Page ID you "
            f"entered. Webhooks are routed by Page ID, so the two must match."))

    previous = _previous_account(db, organization, ChannelType.MESSENGER.value, request.page_id)
    previous_token = own_app_token(previous)

    display_name = request.display_name or await _page_name(
        request.page_id, request.page_access_token)
    account = _upsert_account(
        db, organization, ChannelType.MESSENGER.value,
        external_account_id=request.page_id,
        credentials={"access_token": request.page_access_token, **_own_app_credentials(own)},
        display_name=display_name,
        forget=() if own else (APP_SECRET_KEY,),
    )
    if not await subscribe_app(request.page_id, request.page_access_token,
                               subscribed_fields=MESSENGER_SUBSCRIBED_FIELDS):
        logger.warning(f"Page subscribe failed for {request.page_id}; webhook may need manual subscription")
    await sync_own_app(db, account, own, request.page_access_token, previous_token)
    return to_account_out(db, account)


@router.post("/messenger/signup/pages", response_model=MessengerSignupPagesOut)
async def list_messenger_signup_pages(
    request: MessengerSignupRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
):
    """Step 1 of Facebook Login for Business: trade the code for the customer's
    Pages so they can pick which to connect.

    The Page tokens are sealed into signup_token and never reach the browser;
    only the ids and names come back for the picker.
    """
    check_signup_access(ChannelType.MESSENGER.value, current_user)
    async with logged(organization.id, ChannelType.MESSENGER.value, "dashboard"):
        return await messenger_signup_pages(organization, request)


async def messenger_signup_pages(organization: Organization,
                                 request: MessengerSignupRequest) -> MessengerSignupPagesOut:
    """Trade a Facebook Login for Business code for the Pages it can connect.
    Shared with the server's own finish of a login (meta_signup_finishers)."""
    user_token = await _signup_user_token(request)
    logged_in_at = int(time.time())

    token_info = await _token_info(user_token)
    # A business portfolio's token (a system user's) belongs to no person
    user_id = token_info.get("user_id") if token_info.get("type") == "USER" else None
    pages, unavailable = await _signup_pages(user_token, token_info)
    # Shared but out of reach: an answer with no Pages, so the notice and its
    # business-portfolio login can show instead of a dead end
    if not pages and not unavailable:
        raise HTTPException(status_code=400, detail=(
            "No Facebook Pages were shared with ChatterMate. Run the connect "
            "again and tick the Page you want to use."))

    return MessengerSignupPagesOut(
        signup_token=_seal_signup_pages(organization.id, pages, _meta_login(user_id, logged_in_at)),
        pages=[MessengerPageOut(id=p["id"], name=p.get("name") or p["id"]) for p in pages],
        unavailable_notice=_no_page_role_message(unavailable) if unavailable else None,
    )


@router.post("/messenger/signup/connect", response_model=ChannelAccountOut)
async def connect_messenger_signup(
    request: MessengerSignupConnectRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Step 2: connect the Page the customer picked in step 1.

    page_id is a selector into the list we fetched ourselves, never a caller
    claim: the token stored is the one /me/accounts returned for that Page, so a
    caller cannot connect a Page they do not administer. This is the Messenger
    equivalent of whatsapp_signup_assets.pick_signup_number, and matters for the same reason —
    webhooks resolve accounts by external id with no org scoping.
    """
    check_signup_access(ChannelType.MESSENGER.value, current_user)
    async with logged(organization.id, ChannelType.MESSENGER.value, "dashboard:pick"):
        account = await connect_signup_page(db, organization, request)
    return to_account_out(db, account)


async def connect_signup_page(db: Session, organization: Organization,
                              request: MessengerSignupConnectRequest) -> ChannelAccount:
    """Connect a Page from a signup's sealed list (see connect_messenger_signup)."""
    pages, login = _open_signup_pages(request.signup_token, organization)

    page = next((p for p in pages if p.get("id") == request.page_id), None)
    if page is None or not page.get("access_token"):
        raise HTTPException(status_code=400, detail="That Page was not part of this signup")

    previous_token = own_app_token(_previous_account(db, organization, ChannelType.MESSENGER.value, page["id"]))
    account = _upsert_account(
        db, organization, ChannelType.MESSENGER.value,
        external_account_id=page["id"],
        credentials={"access_token": page["access_token"]},
        display_name=request.display_name or page.get("name") or page["id"],
        forget=(APP_SECRET_KEY,),
        login=login,
    )
    if not await subscribe_app(page["id"], page["access_token"],
                               subscribed_fields=MESSENGER_SUBSCRIBED_FIELDS):
        logger.warning(f"Page subscribe failed for {page['id']} after signup")
    await sync_own_app(db, account, None, page["access_token"], previous_token)
    return account


@router.post("/instagram/login/connect", response_model=ChannelAccountOut)
async def connect_instagram_login(
    request: InstagramLoginRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect an Instagram professional account through Instagram Login.

    Unlike Messenger this needs no Facebook Page: the business signs in with
    Instagram itself, so the login returns exactly one account and there is
    nothing to pick. The token is an Instagram user token, used against
    graph.instagram.com rather than the Facebook graph.
    """
    check_signup_access(ChannelType.INSTAGRAM.value, current_user)
    async with logged(organization.id, ChannelType.INSTAGRAM.value, "dashboard"):
        account = await complete_instagram_login(db, organization, request)
    return to_account_out(db, account)


async def complete_instagram_login(db: Session, organization: Organization,
                                   request: InstagramLoginRequest) -> ChannelAccount:
    """Trade an Instagram Login code and connect its account (see
    connect_instagram_login). Shared with the server's own finish of a login."""
    ok, data = await exchange_instagram_code(request.code, request.redirect_uri)
    token_data = instagram_token_payload(data) if ok else {}
    access_token = token_data.get("access_token")
    user_id = token_data.get("user_id")
    if not access_token or not user_id:
        # The code is single-use and short-lived, so a stale or replayed one
        # lands here rather than on a Graph error later.
        raise HTTPException(status_code=400, detail=graph_detail(
            data, "Could not complete Instagram login — please try connecting again"))

    logged_in_at = int(time.time())

    # The login token lasts about an hour; without extending it the connection
    # dies silently mid-conversation. Best-effort, like the Page flow.
    ok, extended = await exchange_instagram_long_lived(access_token)
    if ok and extended.get("access_token"):
        access_token = extended["access_token"]
    else:
        logger.warning("Could not extend the Instagram token; it may expire within the hour")

    ok, profile = await graph_get("me", access_token,
                                  params={"fields": "id,user_id,username"},
                                  base=GRAPH_INSTAGRAM_BASE)
    username = profile.get("username") if ok else None
    # Webhooks route Instagram events by the professional account id, which /me
    # reports as user_id. The login response also carries a user_id but it can
    # be app-scoped, and keying on the wrong one means inbound DMs never match
    # any account — silently, with no error. Prefer the authoritative one.
    account_id = str((profile.get("user_id") if ok else None) or user_id)

    previous_token = own_app_token(_previous_account(db, organization, ChannelType.INSTAGRAM.value, account_id))
    account = _upsert_account(
        db, organization, ChannelType.INSTAGRAM.value,
        external_account_id=account_id,
        credentials={"access_token": access_token},
        display_name=request.display_name or ("@" + (username or account_id)),
        forget=(APP_SECRET_KEY,),
        # /me's own id is the person's id for our app
        login=_meta_login((profile.get("id") if ok else None) or user_id, logged_in_at),
    )
    # Was it connected by hand before? It now holds an Instagram Login token
    ChannelAccountRepository(db).update_settings(account, {}, remove=(PAGE_ID_SETTING,))
    if not await subscribe_instagram_app(access_token):
        logger.warning(f"Instagram webhook subscribe failed for {account_id}; DMs may not arrive")
    await sync_own_app(db, account, None, access_token, previous_token)
    return account


@router.post("/instagram", response_model=ChannelAccountOut)
async def connect_instagram(
    request: InstagramConnectRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect an Instagram professional account with its linked Facebook
    Page's token, from ChatterMate's app or the customer's own.

    Instagram DMs come through the Page: the Page must subscribe the app, and
    the token only works on the Facebook graph (see PAGE_ID_SETTING). A token
    from the customer's own app also needs that app's secret, since Meta signs
    its webhooks with it (see meta_own_app)."""
    own = await _own_app(request.page_access_token, request.app_secret)
    ok, info = await debug_token(request.page_access_token,
                                 app_id=own.app_id if own else None,
                                 app_secret=own.secret if own else None)
    if not ok or not info.get("is_valid"):
        raise HTTPException(status_code=400, detail=graph_detail(
            info, "That token is not valid — generate a fresh Page access token"))
    if info.get("type") != "PAGE":
        raise HTTPException(status_code=400, detail=(
            f"That is a {str(info.get('type', 'user')).lower()} access token, not a Page "
            f"access token. Use the token of the Facebook Page your Instagram account is linked to."))
    page_id = str(info.get("profile_id"))

    ok, data = await graph_get(request.ig_id, request.page_access_token,
                               params={"fields": "id,username"})
    if not ok:
        raise HTTPException(status_code=400, detail=graph_detail(data, (
            "Could not read that Instagram account with this token. Check the account is "
            "linked to the token's Facebook Page and the token has instagram_basic and "
            "instagram_manage_messages.")))
    # Webhook routing matches entry.id against this value, so reject anything
    # that isn't the actual IG business-account id (e.g. a pasted Page id —
    # the page token can read that node too, so ok=True alone isn't enough).
    if str(data.get("id")) != request.ig_id:
        raise HTTPException(status_code=400,
                            detail="The ID entered is not an Instagram professional account ID")

    previous_token = own_app_token(_previous_account(db, organization, ChannelType.INSTAGRAM.value, request.ig_id))
    account = _upsert_account(
        db, organization, ChannelType.INSTAGRAM.value,
        external_account_id=request.ig_id,
        credentials={"access_token": request.page_access_token, **_own_app_credentials(own)},
        display_name=request.display_name or f"@{data.get('username', request.ig_id)}",
        forget=() if own else (APP_SECRET_KEY,),
    )
    ChannelAccountRepository(db).update_settings(account, {PAGE_ID_SETTING: page_id})
    # Instagram DMs reach the app through the Page's subscription
    if not await subscribe_app(page_id, request.page_access_token,
                               subscribed_fields=MESSENGER_SUBSCRIBED_FIELDS):
        logger.warning(f"Page subscribe failed for {page_id} (Instagram {request.ig_id}); DMs may not arrive")
    await sync_own_app(db, account, own, request.page_access_token, previous_token)
    return to_account_out(db, account)


@router.delete("/{account_id}")
async def disconnect_meta_account(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Disconnect a WhatsApp/Messenger/Instagram account."""
    account = get_org_account_or_404(db, account_id, organization)
    if account.channel_type not in (ChannelType.WHATSAPP.value,
                                    ChannelType.MESSENGER.value,
                                    ChannelType.INSTAGRAM.value):
        raise HTTPException(status_code=404, detail="Channel account not found")
    delete_account_or_500(db, account)
    await leave_own_app(account)
    return {"status": "disconnected"}
