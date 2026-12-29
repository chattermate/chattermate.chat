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

The SSO endpoints end to end, with the provider itself replaced: the code
exchange and ID-token verification are stubbed, everything on our side
(state and its browser cookie, account linking, avatar, shop linking,
session cookies, redirects) is real.
"""

import base64
import hashlib
import time
import uuid
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.responses import RedirectResponse
from jose import jwt
from sqlalchemy.orm import sessionmaker

from app.api import sso as sso_api
from app.api import user_identities as identities_api
from app.api import users as users_api
from app.core.config import settings
from app.database import get_db
from app.models.auth_session import AuthSession
from app.models.organization import Organization
from app.models.role import Role
from app.models.shopify.shopify_shop import ShopifyShop
from app.models.user import User
from app.models.user_identity import UserIdentity
from app.services import profile_pictures
from app.services import sso as sso_service
from app.core.enterprise_hooks import EnterpriseHookBroken
from app.services import sign_in_policy, sso_connections, sso_signup, sso_state
from app.services.sso_providers import MicrosoftProvider, SsoError
from app.services.auth_sessions import issue_tokens, session_id_of
from app.services.sign_in_policy import SignInRefused

# The SSO router on its own, like the other API test modules do: app.main's
# `app` is the socket.io wrapper, which has no dependency_overrides. Plus the
# users routes the dashboard calls next (/users/me) and the admin's identities.
app = FastAPI()
app.include_router(sso_api.router, prefix="/api/v1/sso")
app.include_router(users_api.router, prefix="/api/v1/users")
app.include_router(identities_api.router, prefix="/api/v1/users")

GOOGLE_DISCOVERY = {
    "issuer": "https://accounts.google.com",
    "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
    "token_endpoint": "https://oauth2.googleapis.com/token",
    "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
}
SSO_OK = "https://app.example.test/login?sso=ok"
PHOTO_URL = "/api/v1/uploads/user/org/u/profile.png"


@pytest.fixture(autouse=True)
def community_edition(monkeypatch):
    """No enterprise signup handler unless a test installs one (signup_handler),
    whether or not an enterprise module is checked out next to the tests. No
    organization sign-in either, unless a test sets one up (connection)."""
    monkeypatch.setattr(sso_signup, "enterprise_hook", lambda module, name: None)
    monkeypatch.setattr(sso_connections, "enterprise_hook", lambda module, name: None)


@pytest.fixture
def client(db, monkeypatch) -> TestClient:
    """A client on the test database with the REAL cookie authentication, so
    /users/me is exercised the way the dashboard reaches it. https, because
    the cookies are Secure and would otherwise not be sent back."""
    def override_get_db():
        yield db
    app.dependency_overrides[get_db] = override_get_db
    # The photo is adopted after the response, in sessions of its own.
    monkeypatch.setattr(profile_pictures, "_open_session", lambda: sessionmaker(bind=db.get_bind())())
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def _common_settings(monkeypatch):
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://app.example.test")
    monkeypatch.setattr(settings, "BACKEND_URL", "https://api.example.test")
    monkeypatch.setattr(settings, "PASSWORD_LOGIN_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_SSO_HOSTED_DOMAIN", "")


@pytest.fixture
def google_only(monkeypatch):
    _common_settings(monkeypatch)
    monkeypatch.setattr(settings, "GOOGLE_SSO_CLIENT_ID", "google-client")
    monkeypatch.setattr(settings, "GOOGLE_SSO_CLIENT_SECRET", "google-secret")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_ID", "")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_SECRET", "")
    monkeypatch.setattr(sso_service, "discovery", AsyncMock(return_value=GOOGLE_DISCOVERY))
    sso_service.clear_caches()
    yield
    sso_service.clear_caches()


@pytest.fixture
def microsoft_common(monkeypatch):
    """Microsoft open to every directory, the default tenant."""
    _common_settings(monkeypatch)
    monkeypatch.setattr(settings, "GOOGLE_SSO_CLIENT_ID", "")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_ID", "ms-client")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_SECRET", "ms-secret")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_TENANT", "common")
    monkeypatch.setattr(sso_service, "discovery", AsyncMock(return_value={
        **GOOGLE_DISCOVERY, "authorization_endpoint": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    }))


def _query_of(response) -> dict:
    assert response.status_code == 302
    return {k: v[0] for k, v in parse_qs(urlparse(response.headers["location"]).query).items()}


def _error_of(response) -> str:
    return _query_of(response).get("sso_error", "")


def _begin(client: TestClient, query: str = "", provider: str = "google") -> dict:
    """Start a sign-in and return the query the provider was sent (state, nonce...).
    The client keeps the state cookie, as the browser would."""
    return _query_of(client.get(f"/api/v1/sso/{provider}/start{query}", follow_redirects=False))


def _started(client: TestClient, state: str) -> dict:
    """What this browser's state cookie holds for the sign-in."""
    return jwt.decode(client.cookies.get(f"sso_{state}"), sso_state.signing_key(), algorithms=["HS256"])


def _callback(client: TestClient, query: dict, provider: str = "google"):
    return client.get(f"/api/v1/sso/{provider}/callback?code=abc&state={query['state']}", follow_redirects=False)


def _provider_says(monkeypatch, claims: dict, photo=None, tokens=None):
    exchange = AsyncMock(return_value=tokens or {"id_token": "id", "access_token": "at"})
    monkeypatch.setattr(sso_service, "exchange_code", exchange)
    verify = AsyncMock(return_value=claims)
    monkeypatch.setattr(sso_service, "verify_id_token", verify)
    fetch = AsyncMock(return_value=photo)
    monkeypatch.setattr(profile_pictures, "fetch_provider_photo", fetch)
    monkeypatch.setattr(profile_pictures, "store_profile_picture", AsyncMock(return_value=PHOTO_URL))
    return exchange, verify, fetch


def _google_claims(email: str, sub: str = "g-1", **extra) -> dict:
    return {"iss": "https://accounts.google.com", "sub": sub, "email": email, "email_verified": True,
            "name": "Someone From SSO", "picture": "https://lh3.googleusercontent.com/a/x=s96-c", **extra}


@pytest.fixture
def gmail_user(db, test_user: User) -> User:
    """A team member whose address Google is the authority for."""
    test_user.email = "test.user@gmail.com"
    db.commit()
    return test_user


def _link(db, user: User, sub: str = "g-1") -> UserIdentity:
    link = UserIdentity(user_id=user.id, provider="google", issuer="https://accounts.google.com", subject=sub, email=user.email)
    db.add(link)
    db.commit()
    return link


def _no_providers(monkeypatch):
    for name in ("GOOGLE_SSO_CLIENT_ID", "GOOGLE_SSO_CLIENT_SECRET", "MICROSOFT_SSO_CLIENT_ID", "MICROSOFT_SSO_CLIENT_SECRET"):
        monkeypatch.setattr(settings, name, "")


# --- config --------------------------------------------------------------------

def test_config_lists_only_what_is_configured(client: TestClient, google_only):
    assert client.get("/api/v1/sso/config").json() == {
        "providers": [{"key": "google", "label": "Google"}],
        "password_login": True,
    }


def test_config_is_empty_without_configuration(client: TestClient, monkeypatch):
    _no_providers(monkeypatch)
    assert client.get("/api/v1/sso/config").json() == {"providers": [], "password_login": True}


def test_the_login_page_leads_with_sso_once_switched(client: TestClient, google_only, monkeypatch):
    monkeypatch.setattr(settings, "PASSWORD_LOGIN_ENABLED", False)
    assert client.get("/api/v1/sso/config").json()["password_login"] is False


def test_the_password_form_leads_without_a_provider(client: TestClient, monkeypatch):
    _no_providers(monkeypatch)
    monkeypatch.setattr(settings, "PASSWORD_LOGIN_ENABLED", False)
    assert client.get("/api/v1/sso/config").json()["password_login"] is True


# --- start ---------------------------------------------------------------------

def test_start_sends_the_browser_to_the_provider(client: TestClient, google_only):
    response = client.get("/api/v1/sso/google/start", follow_redirects=False)
    location = response.headers["location"]
    assert location.startswith(GOOGLE_DISCOVERY["authorization_endpoint"] + "?")
    query = _query_of(response)
    assert query["client_id"] == "google-client"
    assert query["redirect_uri"] == "https://api.example.test/api/v1/sso/google/callback"
    assert (query["response_type"], query["scope"], query["prompt"]) == ("code", "openid email profile", "select_account")
    assert query["code_challenge_method"] == "S256"

    # Everything the callback needs is in this browser's cookie, nothing on the server.
    started = _started(client, query["state"])
    assert (started["provider"], started["nonce"], started["carry"]) == ("google", query["nonce"], {})
    # The verifier it keeps hashes to the challenge the provider was sent.
    assert base64.urlsafe_b64encode(hashlib.sha256(started["verifier"].encode()).digest()).rstrip(b"=").decode() == query["code_challenge"]
    header = response.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api/v1/sso"):
        assert attribute.lower() in header.lower()


def test_start_carries_only_the_login_page_parameters(client: TestClient, google_only):
    query = _begin(client, "?redirect=%2Fconversations&shopify_flow=1&shop_id=7&shop=s.myshopify.com"
                           "&host=aG9zdA&embedded=true&sso_error=x&evil=1&return_to=%2Fshopify%2Fagent-selection")
    assert _started(client, query["state"])["carry"] == {
        "redirect": "/conversations", "shopify_flow": "1", "shop_id": "7", "shop": "s.myshopify.com",
        "host": "aG9zdA", "embedded": "true", "return_to": "/shopify/agent-selection"}


@pytest.mark.parametrize("param", ["redirect", "return_to"])
@pytest.mark.parametrize("value", ["https://evil.example/", "//evil.example/x", "/%5Cevil.example", "evil",
                                   # Browsers strip tabs and newlines: these are //evil.example.
                                   "/%09/evil.example", "/%0a/evil.example", "/%0d/evil.example", "/%20/evil.example"])
def test_start_drops_a_destination_off_the_dashboard(client: TestClient, google_only, param, value):
    query = _begin(client, f"?{param}={value}&shop_id=7")
    assert _started(client, query["state"])["carry"] == {"shop_id": "7"}


def test_start_drops_an_oversized_parameter(client: TestClient, google_only):
    query = _begin(client, "?shop_id=7&host=" + "h" * 300)
    assert _started(client, query["state"])["carry"] == {"shop_id": "7"}


def test_a_typed_address_takes_the_provider_straight_to_that_account(client: TestClient, google_only):
    response = client.post("/api/v1/sso/google/start?redirect=%2Fconversations",
                           data={"login_hint": "sam@acme.example"}, follow_redirects=False)
    query = _query_of(response)
    # The providers ignore a hint while the chooser is forced, so it isn't.
    assert query["login_hint"] == "sam@acme.example"
    assert "prompt" not in query
    started = _started(client, query["state"])
    # The address goes to the provider only: never into the browser's cookie.
    assert started["carry"] == {"redirect": "/conversations"}
    assert "sam@acme.example" not in str(started)


@pytest.mark.parametrize("hint", ["", "   ", "not-an-address", "sam@", "@acme.example", "a b@acme.example",
                                  "x" * 250 + "@acme.example"])
def test_anything_but_an_address_is_no_hint(client: TestClient, google_only, hint):
    response = client.post("/api/v1/sso/google/start", data={"login_hint": hint}, follow_redirects=False)
    if response.status_code == 422:
        # Longer than any address: refused before it's looked at.
        assert len(hint) > 254
        return
    query = _query_of(response)
    assert "login_hint" not in query
    assert query["prompt"] == "select_account"


def test_a_posted_start_without_a_hint_offers_the_chooser(client: TestClient, google_only):
    query = _query_of(client.post("/api/v1/sso/google/start", follow_redirects=False))
    assert query["prompt"] == "select_account"


def test_a_hosted_domain_is_asked_for(client: TestClient, google_only, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_SSO_HOSTED_DOMAIN", "acme.test")
    assert _begin(client)["hd"] == "acme.test"


@pytest.mark.parametrize("provider", ["microsoft", "okta"])
def test_start_is_404_for_an_unconfigured_or_unknown_provider(client: TestClient, google_only, provider):
    assert client.get(f"/api/v1/sso/{provider}/start", follow_redirects=False).status_code == 404


@pytest.mark.parametrize("failure", [httpx.ConnectError("down"), sso_service.SsoError("provider_error", "no authorization_endpoint")])
def test_start_returns_to_the_login_page_when_the_provider_is_unreachable(client: TestClient, google_only, monkeypatch, failure):
    monkeypatch.setattr(sso_service, "discovery", AsyncMock(side_effect=failure))
    response = client.get("/api/v1/sso/google/start?shop_id=7", follow_redirects=False)
    assert response.headers["location"] == "https://app.example.test/login?sso_error=provider_error&shop_id=7"
    assert "set-cookie" not in response.headers


# --- callback ------------------------------------------------------------------

def test_callback_links_and_signs_in_an_existing_user(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    query = _begin(client)
    started = _started(client, query["state"])
    # Case must not matter: the provider's spelling of the address is theirs.
    exchange, verify, _ = _provider_says(monkeypatch, _google_claims(gmail_user.email.upper()), photo=(b"\x89PNG", "image/png"))

    response = _callback(client, query)

    assert response.headers["location"] == SSO_OK
    for cookie in ("access_token", "refresh_token", "user_info"):
        assert cookie in response.cookies
    assert f"sso_{query['state']}" not in client.cookies  # spent
    # The verifier and nonce from the start are what the provider is held to.
    assert exchange.call_args.args[2] == started["verifier"]
    assert verify.call_args.args[2] == query["nonce"]
    link = db.query(UserIdentity).one()
    assert (link.user_id, link.provider, link.issuer, link.subject) == (gmail_user.id, "google", "https://accounts.google.com", "g-1")
    session = db.query(AuthSession).filter(AuthSession.user_id == gmail_user.id).one()
    assert (session.auth_method, session.identity_id) == ("sso", link.id)
    db.refresh(gmail_user)
    assert gmail_user.profile_pic == PHOTO_URL
    assert gmail_user.is_online is True

    # The dashboard then picks the user up from the cookies it was just given.
    me = client.get("/api/v1/users/me")
    assert me.status_code == 200
    assert me.json()["email"] == gmail_user.email

    # The browser dropped the spent state cookie, so a second callback gets nothing.
    assert _error_of(_callback(client, query)) == "invalid_state"


def test_a_replayed_state_cookie_is_stopped_by_the_spent_code(client: TestClient, gmail_user: User, google_only, monkeypatch):
    """Nothing is kept on the server, so a captured state cookie is good for
    its ten minutes. What stops a replay is the provider: an authorization
    code works once."""
    query = _begin(client)
    captured = client.cookies.get(f"sso_{query['state']}")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _callback(client, query).headers["location"] == SSO_OK

    client.cookies.set(f"sso_{query['state']}", captured)
    monkeypatch.setattr(sso_service, "exchange_code", AsyncMock(
        side_effect=sso_service.SsoError("provider_error", "invalid_grant: code already redeemed")))
    assert _error_of(_callback(client, query)) == "provider_error"


def test_starting_again_replaces_an_unfinished_sign_in(client: TestClient, gmail_user: User, google_only, monkeypatch):
    """Back from the provider and click again: the abandoned state cookie goes,
    so retries never pile up past what proxies accept in a Cookie header."""
    first = _begin(client)
    second = _begin(client)
    assert [name for name in client.cookies.keys() if name.startswith("sso_")] == [f"sso_{second['state']}"]
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _callback(client, first).headers["location"].endswith("sso_error=invalid_state")
    assert _callback(client, second).headers["location"] == SSO_OK


def test_a_new_sign_in_ends_the_session_the_browser_had(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    _callback(client, _begin(client))
    before = session_id_of(client.cookies.get("access_token"))
    _callback(client, _begin(client))
    assert db.get(AuthSession, uuid.UUID(before)).revoked_at is not None
    assert db.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).count() == 1


def test_callback_hands_the_login_page_parameters_back(client: TestClient, gmail_user: User, google_only, monkeypatch):
    query = _begin(client, "?redirect=%2Fconversations&shopify_flow=1")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _query_of(_callback(client, query)) == {"sso": "ok", "redirect": "/conversations", "shopify_flow": "1"}


def test_callback_refuses_a_link_started_in_another_browser(client: TestClient, gmail_user: User, google_only, monkeypatch):
    """Login CSRF: someone else's callback link must not sign this browser in."""
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    client.cookies.clear()
    response = _callback(client, query)
    assert _error_of(response) == "invalid_state"
    assert "access_token" not in response.cookies


def test_callback_refuses_a_forged_state_cookie(client: TestClient, gmail_user: User, google_only, monkeypatch):
    query = _begin(client)
    forged = jwt.encode({"state": query["state"], "type": "sso_state", "provider": "google", "nonce": "n",
                         "verifier": "v", "carry": {}, "exp": int(time.time()) + 60}, "not-our-secret", algorithm="HS256")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    client.cookies.clear()
    client.cookies.set(f"sso_{query['state']}", forged)
    assert _error_of(_callback(client, query)) == "invalid_state"


def test_a_cookie_for_another_provider_is_refused(client: TestClient, gmail_user: User, google_only, monkeypatch):
    query = _begin(client)
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_ID", "ms-client")
    monkeypatch.setattr(settings, "MICROSOFT_SSO_CLIENT_SECRET", "ms-secret")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query, provider="microsoft")) == "invalid_state"


def test_linked_account_signs_in_whatever_address_it_now_carries(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    _link(db, gmail_user)
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims("renamed@elsewhere.test", email_verified=False))
    assert _callback(client, query).headers["location"] == SSO_OK
    link = db.query(UserIdentity).one()
    assert link.last_login_at is not None
    assert link.email == "renamed@elsewhere.test"


def test_linked_account_of_a_deactivated_user_is_turned_away(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    _link(db, gmail_user)
    gmail_user.is_active = False
    db.commit()
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query)) == "account_inactive"


def test_a_recreated_google_account_is_not_linked_on_its_own(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    _link(db, gmail_user, sub="g-old")
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email, sub="g-new"))
    response = _callback(client, query)
    assert _error_of(response) == "already_linked"
    assert "access_token" not in response.cookies


def test_callback_keeps_a_picture_the_user_uploaded(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    gmail_user.profile_pic = "/api/v1/uploads/user/kept.png"
    db.commit()
    query = _begin(client)
    _, _, fetch = _provider_says(monkeypatch, _google_claims(gmail_user.email), photo=(b"\x89PNG", "image/png"))
    assert _callback(client, query).headers["location"] == SSO_OK
    fetch.assert_not_awaited()
    db.refresh(gmail_user)
    assert gmail_user.profile_pic == "/api/v1/uploads/user/kept.png"


def test_callback_keeps_signing_in_when_there_is_no_photo(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email), photo=None)
    assert _callback(client, query).headers["location"] == SSO_OK
    db.refresh(gmail_user)
    assert gmail_user.profile_pic is None


def test_callback_links_the_shopify_store_the_sign_in_started_from(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    other = Organization(name="Other", domain="other.example", timezone="UTC")
    db.add(other)
    db.flush()
    unclaimed = ShopifyShop(shop_domain="new.myshopify.com", is_installed=True)
    theirs = ShopifyShop(shop_domain="theirs.myshopify.com", is_installed=True, organization_id=other.id)
    db.add_all([unclaimed, theirs])
    db.commit()
    _provider_says(monkeypatch, _google_claims(gmail_user.email))

    for shop in (unclaimed, theirs):
        query = _begin(client, f"?shopify_flow=1&shop_id={shop.id}")
        assert _query_of(_callback(client, query))["sso"] == "ok"

    db.refresh(unclaimed)
    db.refresh(theirs)
    assert unclaimed.organization_id == gmail_user.organization_id
    assert theirs.organization_id == other.id


def test_callback_turns_away_an_address_without_an_account(client: TestClient, google_only, monkeypatch):
    query = _begin(client, "?shop_id=7")
    _provider_says(monkeypatch, _google_claims("nobody@gmail.com"))
    response = _callback(client, query)
    assert _query_of(response) == {"sso_error": "no_account", "shop_id": "7"}
    assert "access_token" not in response.cookies


def test_callback_turns_away_a_deactivated_user(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    gmail_user.is_active = False
    db.commit()
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query)) == "account_inactive"


def test_callback_refuses_an_address_two_users_share_in_different_case(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    db.add(User(organization_id=gmail_user.organization_id, email=gmail_user.email.upper(), full_name="Twin",
                hashed_password="x", is_active=True, role_id=gmail_user.role_id))
    db.commit()
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query)) == "ambiguous_account"
    assert db.query(UserIdentity).count() == 0


def test_google_must_be_the_authority_for_the_address(client: TestClient, db, test_user: User, google_only, monkeypatch):
    """test.user@example.com on a plain Google account: verified once, not vouched for now."""
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(test_user.email))
    assert _error_of(_callback(client, query)) == "email_unverified"
    assert db.query(UserIdentity).count() == 0


def test_a_workspace_account_of_the_addresss_domain_links(client: TestClient, db, test_user: User, google_only, monkeypatch):
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(test_user.email, hd="example.com"))
    assert _callback(client, query).headers["location"] == SSO_OK


def test_callback_requires_google_to_have_verified_the_address(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email, email_verified=False))
    assert _error_of(_callback(client, query)) == "email_unverified"


def test_a_hosted_domain_turns_other_google_accounts_away(client: TestClient, gmail_user: User, google_only, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_SSO_HOSTED_DOMAIN", "acme.test")
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query)) == "wrong_domain"


def test_microsoft_directory_address_cannot_link_an_account(client: TestClient, db, test_user: User, microsoft_common, monkeypatch):
    """nOAuth: any tenant's admin can give a user someone else's address."""
    query = _begin(client, provider="microsoft")
    _provider_says(monkeypatch, {"iss": "https://login.microsoftonline.com/attacker/v2.0", "tid": "attacker",
                                 "sub": "ms-1", "oid": "o-1", "email": test_user.email})
    response = _callback(client, query, provider="microsoft")
    assert _error_of(response) == "email_unverified"
    assert "access_token" not in response.cookies
    assert db.query(UserIdentity).count() == 0


def test_microsoft_verified_domain_links_by_object_id(client: TestClient, db, test_user: User, microsoft_common, monkeypatch):
    query = _begin(client, provider="microsoft")
    _provider_says(monkeypatch, {"iss": "https://login.microsoftonline.com/acme/v2.0", "tid": "acme",
                                 "sub": "pairwise", "oid": "o-1", "email": test_user.email, "xms_edov": True})
    assert _callback(client, query, provider="microsoft").headers["location"] == SSO_OK
    link = db.query(UserIdentity).one()
    assert (link.provider, link.issuer, link.subject) == ("microsoft", "https://login.microsoftonline.com/acme/v2.0", "o-1")


def test_a_sign_in_policy_can_refuse(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    def refuse(db_, user, method, identity=None):
        assert (method, identity.email) == ("sso", gmail_user.email)
        raise SignInRefused("not today")
    monkeypatch.setattr(sso_api, "check_sign_in", refuse)
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    response = _callback(client, query)
    assert _error_of(response) == "sign_in_refused"
    assert "not today" not in response.headers["location"]
    assert db.query(UserIdentity).count() == 0  # rolled back with the refusal


def test_callback_reports_a_bad_token_without_detail(client: TestClient, google_only, monkeypatch):
    query = _begin(client)
    monkeypatch.setattr(sso_service, "exchange_code", AsyncMock(return_value={"id_token": "forged"}))
    monkeypatch.setattr(sso_service, "verify_id_token", AsyncMock(side_effect=sso_service.SsoError("invalid_token", "signature")))
    response = _callback(client, query)
    assert _error_of(response) == "invalid_token"
    assert "signature" not in response.headers["location"]


def test_callback_reports_an_unreachable_provider(client: TestClient, google_only, monkeypatch):
    query = _begin(client, "?redirect=%2Fx")
    monkeypatch.setattr(sso_service, "exchange_code", AsyncMock(side_effect=httpx.ConnectError("down")))
    assert _query_of(_callback(client, query)) == {"sso_error": "provider_error", "redirect": "/x"}


def test_an_unexpected_failure_lands_on_the_login_page(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    query = _begin(client, "?shop_id=7")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    monkeypatch.setattr(sso_api, "issue_tokens", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    response = _callback(client, query)
    assert _query_of(response) == {"sso_error": "server_error", "shop_id": "7"}
    assert f"sso_{query['state']}" not in client.cookies
    assert db.query(UserIdentity).count() == 0


def test_callback_without_a_code_is_a_provider_error(client: TestClient, google_only):
    query = _begin(client)
    response = client.get(f"/api/v1/sso/google/callback?error=access_denied&state={query['state']}", follow_redirects=False)
    assert _error_of(response) == "provider_error"


def _age_state(client: TestClient, state: str) -> None:
    """Make this browser's sign-in older than its ten minutes."""
    claims = {**_started(client, state), "exp": int(time.time()) - 1}
    client.cookies.clear()
    client.cookies.set(f"sso_{state}", jwt.encode(claims, sso_state.signing_key(), algorithm="HS256"))


def test_a_sign_in_that_took_too_long_keeps_the_shopify_flow(client: TestClient, gmail_user: User, google_only, monkeypatch):
    """Retrying from the login page must land in the same install flow."""
    query = _begin(client, "?shopify_flow=1&shop_id=7&return_to=%2Fshopify%2Fagents")
    _age_state(client, query["state"])
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _query_of(_callback(client, query)) == {
        "sso_error": "invalid_state", "shopify_flow": "1", "shop_id": "7", "return_to": "/shopify/agents",
    }
    assert "access_token" not in client.cookies


def test_a_provider_switched_off_mid_sign_in_lands_on_the_login_page(client: TestClient, google_only, monkeypatch):
    query = _begin(client, "?redirect=%2Fx")
    monkeypatch.setattr(settings, "GOOGLE_SSO_CLIENT_ID", "")
    response = _callback(client, query)
    assert _query_of(response) == {"sso_error": "provider_error", "redirect": "/x"}
    assert f"sso_{query['state']}" not in client.cookies


def test_a_member_of_an_inactive_organization_is_turned_away(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    gmail_user.organization.is_active = False
    db.commit()
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, _begin(client))) == "account_inactive"
    assert db.query(AuthSession).count() == 0


def test_start_drops_a_parameter_that_is_not_plain_ascii(client: TestClient, google_only):
    """JSON escapes it several-fold: 256 such characters would push the state
    cookie past what a browser keeps, and the sign-in would fail."""
    query = _begin(client, "?shop=" + "%C3%A9" * 200 + "&shop_id=7")
    assert _started(client, query["state"])["carry"] == {"shop_id": "7"}


def test_sso_only_mode_signs_in_and_ends_the_users_password_sessions(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    """The real policy on the SSO path: allowed, and the password sessions it
    would now refuse are ended rather than left to refresh."""
    monkeypatch.setattr(settings, "PASSWORD_LOGIN_ENABLED", False)
    password_token, _ = issue_tokens(db, gmail_user.id, gmail_user.organization_id, auth_method="password")
    db.commit()
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _callback(client, _begin(client)).headers["location"] == SSO_OK
    db.expire_all()
    assert db.get(AuthSession, uuid.UUID(session_id_of(password_token))).revoked_at is not None
    assert db.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).one().auth_method == "sso"


def test_an_enterprise_policy_refusal_reaches_the_login_page(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    def enterprise(db_, user, method, identity, session_id=None):
        raise SignInRefused("SSO is not allowed for this organization")
    monkeypatch.setattr(sign_in_policy, "_enterprise_rules", lambda: enterprise)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, _begin(client))) == "sign_in_refused"
    assert db.query(AuthSession).count() == 0


def test_callback_with_an_unknown_state_is_rejected(client: TestClient, google_only):
    response = client.get("/api/v1/sso/google/callback?code=abc&state=made-up", follow_redirects=False)
    assert _error_of(response) == "invalid_state"


def test_me_needs_a_signed_in_user(client: TestClient, google_only):
    assert client.get("/api/v1/users/me").status_code == 401


# --- an admin's view of linked accounts ---------------------------------------------

def _signed_in_admin(client: TestClient, user: User, monkeypatch) -> None:
    _provider_says(monkeypatch, _google_claims(user.email))
    assert _callback(client, _begin(client)).headers["location"] == SSO_OK


def test_an_admin_lists_and_unlinks_a_team_members_accounts(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    _signed_in_admin(client, gmail_user, monkeypatch)
    listed = client.get(f"/api/v1/users/{gmail_user.id}/identities").json()
    assert [(i["provider"], i["email"]) for i in listed] == [("google", gmail_user.email)]

    assert client.delete(f"/api/v1/users/{gmail_user.id}/identities/{listed[0]['id']}").status_code == 204
    assert db.query(UserIdentity).count() == 0
    # Unlinking ended the session that account opened, this one included.
    assert client.get("/api/v1/users/me").status_code == 401


def test_unlinking_an_unknown_account_is_404(client: TestClient, gmail_user: User, google_only, monkeypatch):
    _signed_in_admin(client, gmail_user, monkeypatch)
    assert client.delete(f"/api/v1/users/{gmail_user.id}/identities/{uuid.uuid4()}").status_code == 404


def test_another_organizations_team_member_is_404(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    other = Organization(name="Other", domain="other.example", timezone="UTC")
    db.add(other)
    db.flush()
    stranger = User(organization_id=other.id, email="s@other.example", full_name="S", hashed_password="x", is_active=True)
    db.add(stranger)
    db.commit()
    _signed_in_admin(client, gmail_user, monkeypatch)
    assert client.get(f"/api/v1/users/{stranger.id}/identities").status_code == 404
    assert client.delete(f"/api/v1/users/{stranger.id}/identities/{uuid.uuid4()}").status_code == 404


def test_unlinking_needs_permission_to_manage_users(client: TestClient, db, gmail_user: User, google_only, monkeypatch):
    agent_role = Role(name="Agent", organization_id=gmail_user.organization_id)
    db.add(agent_role)
    db.flush()
    agent = User(organization_id=gmail_user.organization_id, email="agent@gmail.com", full_name="A",
                 hashed_password="x", is_active=True, role_id=agent_role.id)
    db.add(agent)
    db.commit()
    link = _link(db, gmail_user)
    _provider_says(monkeypatch, _google_claims(agent.email, sub="g-agent"))
    assert _callback(client, _begin(client)).headers["location"] == SSO_OK
    assert client.get("/api/v1/users/me").json()["email"] == agent.email
    assert client.get(f"/api/v1/users/{gmail_user.id}/identities").status_code == 403
    assert client.delete(f"/api/v1/users/{gmail_user.id}/identities/{link.id}").status_code == 403
    assert db.query(UserIdentity).filter(UserIdentity.id == link.id).count() == 1


# --- signing up (an enterprise handler takes over) -------------------------------

@pytest.fixture
def signup_handler(monkeypatch):
    """An installed enterprise signup handler that records what it was given."""
    calls = []

    def begin_signup(db_, provider, identity, carried):
        calls.append((provider.key, identity.email, identity.email_trusted, carried))
        return RedirectResponse("https://app.example.test/signup?sso_signup=1", status_code=302)

    monkeypatch.setattr(sso_signup, "enterprise_hook", lambda module, name: begin_signup)
    return calls


def test_a_signup_with_no_account_is_handed_to_the_signup_handler(client: TestClient, db, google_only, signup_handler, monkeypatch):
    query = _begin(client, "?intent=signup&shop_id=7")
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    response = _callback(client, query)
    assert response.headers["location"] == "https://app.example.test/signup?sso_signup=1"
    assert signup_handler == [("google", "new.person@gmail.com", True, {"shop_id": "7"})]
    assert f"sso_{query['state']}" not in client.cookies
    assert db.query(AuthSession).count() == 0


def test_an_address_the_provider_does_not_vouch_for_is_handed_over_too(client: TestClient, google_only, signup_handler, monkeypatch):
    """The handler falls back to an emailed code for it."""
    query = _begin(client, "?intent=signup")
    _provider_says(monkeypatch, _google_claims("someone@company.test"))
    _callback(client, query)
    assert signup_handler == [("google", "someone@company.test", False, {})]


def test_signing_up_with_an_existing_account_signs_in(client: TestClient, gmail_user: User, google_only, signup_handler, monkeypatch):
    query = _begin(client, "?intent=signup&redirect=%2Fconversations")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _query_of(_callback(client, query)) == {"sso": "ok", "redirect": "/conversations"}
    assert signup_handler == []


# --- signing in from the login page with no account yet ---------------------------

def test_a_login_with_no_account_is_handed_to_the_signup_handler(client: TestClient, db, google_only, signup_handler, monkeypatch):
    """Clicked "Sign in" with no account yet: signed up, as from the signup
    page, with the login page's parameters and a marker saying where it began."""
    query = _begin(client, "?redirect=%2Fconversations&shopify_flow=1&shop_id=7")
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    response = _callback(client, query)
    assert response.headers["location"] == "https://app.example.test/signup?sso_signup=1"
    assert signup_handler == [("google", "new.person@gmail.com", True, {
        "redirect": "/conversations", "shopify_flow": "1", "shop_id": "7", "sso_from": "login",
    })]
    assert f"sso_{query['state']}" not in client.cookies
    assert "access_token" not in response.cookies
    assert db.query(AuthSession).count() == 0
    assert db.query(UserIdentity).count() == 0


@pytest.mark.parametrize("start", ["", "?intent=signup"])
def test_a_deactivated_user_is_told_so_rather_than_signed_up(client: TestClient, db, gmail_user: User, google_only, signup_handler, monkeypatch, start):
    """Their address has an account, switched off: signing up again is no answer."""
    gmail_user.is_active = False
    db.commit()
    query = _begin(client, start)
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _error_of(_callback(client, query)) == "account_inactive"
    assert signup_handler == []


def _unvouched_team_address(db, gmail_user: User, monkeypatch) -> dict:
    return _google_claims(gmail_user.email, email_verified=False)


def _unvouched_stranger(db, gmail_user: User, monkeypatch) -> dict:
    return _google_claims("new.person@company.test")


def _second_google_account(db, gmail_user: User, monkeypatch) -> dict:
    _link(db, gmail_user)
    return _google_claims(gmail_user.email, sub="g-other")


def _address_two_users_share(db, gmail_user: User, monkeypatch) -> dict:
    db.add(User(organization_id=gmail_user.organization_id, email=gmail_user.email.upper(), full_name="Twin",
                hashed_password="x", is_active=True, role_id=gmail_user.role_id))
    db.commit()
    return _google_claims(gmail_user.email)


def _outside_the_hosted_domain(db, gmail_user: User, monkeypatch) -> dict:
    monkeypatch.setattr(settings, "GOOGLE_SSO_HOSTED_DOMAIN", "acme.test")
    return _google_claims("new.person@gmail.com")


@pytest.mark.parametrize("account, code", [
    (_unvouched_team_address, "email_unverified"),
    (_unvouched_stranger, "email_unverified"),
    (_second_google_account, "already_linked"),
    (_address_two_users_share, "ambiguous_account"),
    (_outside_the_hosted_domain, "wrong_domain"),
])
def test_a_login_refused_for_any_other_reason_stays_on_the_login_page(
    client: TestClient, db, gmail_user: User, google_only, signup_handler, monkeypatch, account, code,
):
    """Only "no account has this address" signs up from the login page: the rest
    may be a team member's account and keep their answer."""
    claims = account(db, gmail_user, monkeypatch)
    query = _begin(client, "?shop_id=7")
    _provider_says(monkeypatch, claims)
    response = _callback(client, query)
    assert urlparse(response.headers["location"]).path == "/login"
    assert _query_of(response) == {"sso_error": code, "shop_id": "7"}
    assert signup_handler == []
    assert db.query(UserIdentity).filter(UserIdentity.subject != "g-1").count() == 0


def test_with_signup_offered_a_login_by_an_existing_account_signs_in_and_links_its_store(
    client: TestClient, db, gmail_user: User, google_only, signup_handler, monkeypatch,
):
    shop = ShopifyShop(shop_domain="new.myshopify.com", is_installed=True)
    db.add(shop)
    db.commit()
    query = _begin(client, f"?shopify_flow=1&shop_id={shop.id}")
    _provider_says(monkeypatch, _google_claims(gmail_user.email))
    assert _query_of(_callback(client, query)) == {"sso": "ok", "shopify_flow": "1", "shop_id": str(shop.id)}
    assert signup_handler == []
    db.refresh(shop)
    assert shop.organization_id == gmail_user.organization_id


def test_a_refused_login_does_not_stop_the_next_one_signing_up(client: TestClient, db, gmail_user: User, google_only, signup_handler, monkeypatch):
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims(gmail_user.email, email_verified=False))
    assert _error_of(_callback(client, query)) == "email_unverified"

    query = _begin(client)
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com", sub="g-new"))
    assert _callback(client, query).headers["location"] == "https://app.example.test/signup?sso_signup=1"
    assert signup_handler == [("google", "new.person@gmail.com", True, {"sso_from": "login"})]


def test_without_a_signup_handler_a_login_with_no_account_is_turned_away(client: TestClient, google_only, monkeypatch):
    query = _begin(client, "?redirect=%2Fconversations")
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    response = _callback(client, query)
    assert urlparse(response.headers["location"]).path == "/login"
    assert _query_of(response) == {"sso_error": "no_account", "redirect": "/conversations"}


def test_a_broken_signup_handler_turns_a_login_with_no_account_away(client: TestClient, google_only, monkeypatch):
    def broken(module, name):
        raise EnterpriseHookBroken("No module named 'some_sdk'")
    monkeypatch.setattr(sso_signup, "enterprise_hook", broken)
    query = _begin(client)
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    response = _callback(client, query)
    assert (urlparse(response.headers["location"]).path, _error_of(response)) == ("/login", "no_account")


def test_the_login_marker_is_never_taken_from_the_page(client: TestClient, google_only, signup_handler, monkeypatch):
    """Only the callback says where a sign-in began: a signup page can't pass for the login page."""
    query = _begin(client, "?intent=signup&sso_from=login")
    assert _started(client, query["state"])["carry"] == {"intent": "signup"}
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    _callback(client, query)
    assert signup_handler == [("google", "new.person@gmail.com", True, {})]


def test_signup_errors_land_back_on_the_signup_page(client: TestClient, db, gmail_user: User, google_only, signup_handler, monkeypatch):
    """Errors that are an answer for an existing account aren't the handler's."""
    _link(db, gmail_user)
    query = _begin(client, "?intent=signup&shop_id=7")
    _provider_says(monkeypatch, _google_claims(gmail_user.email, sub="g-other"))
    response = _callback(client, query)
    assert urlparse(response.headers["location"]).path == "/signup"
    assert _query_of(response) == {"sso_error": "already_linked", "shop_id": "7"}
    assert signup_handler == []


def test_without_a_signup_handler_there_is_no_signup(client: TestClient, google_only, monkeypatch):
    monkeypatch.setattr(sso_signup, "enterprise_hook", lambda module, name: None)
    query = _begin(client, "?intent=signup")
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    response = _callback(client, query)
    assert (urlparse(response.headers["location"]).path, _error_of(response)) == ("/signup", "no_account")


def test_a_broken_signup_handler_offers_no_signup(client: TestClient, google_only, monkeypatch):
    def broken(module, name):
        raise EnterpriseHookBroken("No module named 'some_sdk'")
    monkeypatch.setattr(sso_signup, "enterprise_hook", broken)
    query = _begin(client, "?intent=signup")
    _provider_says(monkeypatch, _google_claims("new.person@gmail.com"))
    assert _error_of(_callback(client, query)) == "no_account"


def test_only_the_signup_intent_is_carried(client: TestClient, google_only):
    assert "intent" not in _started(client, _begin(client, "?intent=admin")["state"])["carry"]
    assert _started(client, _begin(client, "?intent=signup")["state"])["carry"] == {"intent": "signup"}


def test_a_signup_that_took_too_long_returns_to_the_signup_page(client: TestClient, google_only):
    query = _begin(client, "?intent=signup&shop_id=7")
    _age_state(client, query["state"])
    response = _callback(client, query)
    assert urlparse(response.headers["location"]).path == "/signup"
    assert _query_of(response) == {"sso_error": "invalid_state", "shop_id": "7"}


# --- an organization's own sign-in (app.services.sso_connections) -----------------

CONNECTION_ID = "6f1c2a1e-0d7b-4c55-9a51-2f6b9b1d0c11"
TENANT = "11111111-2222-4333-8444-555555555555"
TENANT_ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
TENANT_DISCOVERY = {
    "issuer": TENANT_ISSUER,
    "authorization_endpoint": f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/authorize",
    "token_endpoint": f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token",
    "jwks_uri": f"https://login.microsoftonline.com/{TENANT}/discovery/v2.0/keys",
}


def _tenant_claims(email: str, oid: str = "o-acme-1", **extra) -> dict:
    return {"iss": TENANT_ISSUER, "tid": TENANT, "sub": "pairwise", "oid": oid, "email": email, **extra}


@pytest.fixture
def connection(monkeypatch):
    """An installed enterprise module with one organization's Microsoft
    directory set up, the operator's own Microsoft sign-in switched off.
    Records what admit() was asked; set `refuse` to make it say no."""
    _common_settings(monkeypatch)
    _no_providers(monkeypatch)
    provider = MicrosoftProvider(
        key="microsoft", label="Acme", scopes="openid email profile User.Read",
        discovery_url=f"https://login.microsoftonline.com/{TENANT}/v2.0/.well-known/openid-configuration",
        client_id="org-client", client_secret="org-secret", trusts_directory_email=True,
    )
    state = {"admitted": [], "refuse": None, "domains": [], "required": False}

    def discover(db_, domain):
        state["domains"].append(domain)
        if domain != "acme.example":
            return None
        return sso_connections.ConnectionOffer(CONNECTION_ID, "microsoft", "Acme", required=state["required"])

    def provider_for(db_, connection_id):
        return provider if connection_id == CONNECTION_ID else None

    def admit(db_, connection_id, user, identity):
        state["admitted"].append((connection_id, user.id, identity.issuer))
        if state["refuse"]:
            raise SsoError(state["refuse"], "not this directory")

    hooks = {"discover": discover, "provider_for": provider_for, "admit": admit}
    monkeypatch.setattr(sso_connections, "enterprise_hook", lambda module, name: hooks[name])
    monkeypatch.setattr(sso_service, "discovery", AsyncMock(return_value=TENANT_DISCOVERY))
    return state


def _begin_connection(client: TestClient, connection_id: str = CONNECTION_ID) -> dict:
    return _begin(client, f"?connection={connection_id}", provider="microsoft")


def test_a_company_sign_in_goes_straight_to_the_typed_account(client: TestClient, connection):
    response = client.post(f"/api/v1/sso/microsoft/start?connection={CONNECTION_ID}",
                           data={"login_hint": "sam@acme.example"}, follow_redirects=False)
    query = _query_of(response)
    assert query["login_hint"] == "sam@acme.example"
    assert _started(client, query["state"])["connection"] == CONNECTION_ID


@pytest.mark.parametrize("params, outcome", [
    ("admin_consent=True&tenant=t1", "granted"),
    ("admin_consent=true", "granted"),
    ("error=access_denied&error_description=The+admin+declined", "refused"),
    ("admin_consent=True&error=consent_required", "refused"),
    ("", "refused"),
])
def test_an_admin_consent_link_comes_back_to_a_notice(client: TestClient, connection, params, outcome):
    # Microsoft returns an admin's approval of our app to the sign-in callback,
    # with no code and the link's fixed state: nothing to sign in, only to say so.
    response = client.get(f"/api/v1/sso/microsoft/callback?state={sso_service.ADMIN_CONSENT_STATE}&{params}",
                          follow_redirects=False)
    assert response.headers["location"] == f"https://app.example.test/login?sso_consent={outcome}"
    assert "access_token" not in response.headers.get("set-cookie", "")
    assert connection["admitted"] == []


def test_discover_names_the_sign_in_a_domain_uses(client: TestClient, connection):
    response = client.post("/api/v1/sso/discover", json={"domain": "ACME.example"})
    assert response.json() == {"provider": {
        "key": "microsoft", "label": "Acme", "connection": CONNECTION_ID, "required": False,
    }}
    assert connection["domains"] == ["acme.example"]


def test_discover_says_when_the_domain_requires_its_sign_in(client: TestClient, connection):
    connection["required"] = True
    response = client.post("/api/v1/sso/discover", json={"domain": "acme.example"})
    assert response.json()["provider"]["required"] is True


def test_discover_answers_nothing_for_other_domains(client: TestClient, connection):
    assert client.post("/api/v1/sso/discover", json={"domain": "other.example"}).json() == {"provider": None}


@pytest.mark.parametrize("domain", ["", "localhost", "a@b.example", "-bad.example", "acme.example/x", "x" * 254])
def test_discover_never_asks_about_something_that_is_not_a_domain(client: TestClient, connection, domain):
    response = client.post("/api/v1/sso/discover", json={"domain": domain})
    assert response.status_code in (200, 422)
    if response.status_code == 200:
        assert response.json() == {"provider": None}
    assert connection["domains"] == []


def test_discover_is_rate_limited_per_client(client: TestClient, connection, monkeypatch):
    counts = {}

    class FakeRedis:
        def get(self, key):
            return counts.get(key)

        def setex(self, key, window, value):
            counts[key] = value

        def incr(self, key):
            counts[key] += 1

        def ttl(self, key):
            return 60

    monkeypatch.setattr(sso_api.settings, "REDIS_ENABLED", True)
    monkeypatch.setattr(sso_api, "get_redis", lambda: FakeRedis())
    monkeypatch.setattr(sso_api.RateLimitConfig, "SSO_DISCOVER_LIMIT", 2)
    statuses = [client.post("/api/v1/sso/discover", json={"domain": "acme.example"}).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]
    assert len(connection["domains"]) == 2


def test_discover_without_an_enterprise_module_offers_nothing(client: TestClient):
    assert client.post("/api/v1/sso/discover", json={"domain": "acme.example"}).json() == {"provider": None}


def test_a_broken_lookup_offers_nothing_rather_than_failing(client: TestClient, monkeypatch):
    def broken(module, name):
        raise EnterpriseHookBroken("No module named 'some_sdk'")
    monkeypatch.setattr(sso_connections, "enterprise_hook", broken)
    assert client.post("/api/v1/sso/discover", json={"domain": "acme.example"}).json() == {"provider": None}


def test_a_connection_starts_at_its_own_directory(client: TestClient, connection):
    query = _begin_connection(client)
    assert query["client_id"] == "org-client"
    assert query["redirect_uri"] == "https://api.example.test/api/v1/sso/microsoft/callback"
    assert _started(client, query["state"])["connection"] == CONNECTION_ID


@pytest.mark.parametrize("connection_id", ["9b0f7f5e-1111-4222-8333-444455556666", "not-a-uuid", "' or 1=1 --"])
def test_an_unknown_connection_does_not_start(client: TestClient, connection, connection_id):
    response = client.get("/api/v1/sso/microsoft/start", params={"connection": connection_id}, follow_redirects=False)
    assert response.status_code == 404


def test_a_connection_starts_only_under_its_own_provider(client: TestClient, connection):
    response = client.get(f"/api/v1/sso/google/start?connection={CONNECTION_ID}", follow_redirects=False)
    assert response.status_code == 404


def test_a_connection_signs_in_a_team_member_its_rules_admit(client: TestClient, db, test_user: User, connection, monkeypatch):
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    response = _callback(client, query, provider="microsoft")
    assert response.headers["location"] == SSO_OK
    assert connection["admitted"] == [(CONNECTION_ID, test_user.id, TENANT_ISSUER)]
    link = db.query(UserIdentity).one()
    assert (link.user_id, link.issuer, link.subject) == (test_user.id, TENANT_ISSUER, "o-acme-1")
    session = db.query(AuthSession).one()
    assert (session.auth_method, session.identity_id) == ("sso", link.id)


def test_a_connection_refusal_links_nothing_and_opens_no_session(client: TestClient, db, test_user: User, connection, monkeypatch):
    connection["refuse"] = "sign_in_refused"
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    response = _callback(client, query, provider="microsoft")
    assert _error_of(response) == "sign_in_refused"
    assert "access_token" not in response.cookies
    assert db.query(UserIdentity).count() == 0
    assert db.query(AuthSession).count() == 0


def _personal_link(db, user: User) -> UserIdentity:
    link = UserIdentity(user_id=user.id, provider="microsoft", issuer="https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0",
                        subject="personal-1", email=user.email)
    db.add(link)
    db.commit()
    return link


def test_the_directory_account_replaces_another_microsoft_account(client: TestClient, db, test_user: User, connection, monkeypatch):
    _personal_link(db, test_user)
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    assert _callback(client, query, provider="microsoft").headers["location"] == SSO_OK
    link = db.query(UserIdentity).one()
    assert (link.user_id, link.issuer, link.subject) == (test_user.id, TENANT_ISSUER, "o-acme-1")


def test_a_refused_directory_account_leaves_the_other_one_linked(client: TestClient, db, test_user: User, connection, monkeypatch):
    _personal_link(db, test_user)
    connection["refuse"] = "sign_in_refused"
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    assert _error_of(_callback(client, query, provider="microsoft")) == "sign_in_refused"
    db.expire_all()
    assert [link.subject for link in db.query(UserIdentity).all()] == ["personal-1"]


def test_a_connection_is_never_a_way_to_sign_up(client: TestClient, connection, signup_handler, monkeypatch):
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims("stranger@acme.example"))
    assert _error_of(_callback(client, query, provider="microsoft")) == "no_account"
    assert signup_handler == []
    assert connection["admitted"] == []


def test_a_connection_removed_mid_sign_in_lands_on_the_login_page(client: TestClient, test_user: User, connection, monkeypatch):
    query = _begin_connection(client)
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    gone = {"provider_for": lambda db_, connection_id: None}
    monkeypatch.setattr(sso_connections, "enterprise_hook", lambda module, name: gone.get(name))
    assert _error_of(_callback(client, query, provider="microsoft")) == "provider_error"


@pytest.mark.parametrize("lost", ["expired", "cookie_gone"])
def test_a_connection_sign_in_that_took_too_long_says_so(client: TestClient, test_user: User, connection, monkeypatch, lost):
    """Not "the provider refused it": the operator's own Microsoft sign-in
    being off must not change what an expired company sign-in is told."""
    query = _begin_connection(client)
    if lost == "expired":
        _age_state(client, query["state"])
    else:
        client.cookies.clear()
    _provider_says(monkeypatch, _tenant_claims(test_user.email))
    assert _error_of(_callback(client, query, provider="microsoft")) == "invalid_state"
    assert connection["admitted"] == []


def test_a_plain_microsoft_sign_in_cannot_borrow_a_connection(client: TestClient, connection):
    """Without ?connection the operator's provider is used, and it is off here."""
    assert client.get("/api/v1/sso/microsoft/start", follow_redirects=False).status_code == 404


def test_rules_that_fail_to_load_admit_no_one(db, test_user: User, monkeypatch):
    def broken(module, name):
        raise EnterpriseHookBroken("No module named 'some_sdk'")
    monkeypatch.setattr(sso_connections, "enterprise_hook", broken)
    identity = sso_service.SsoIdentity(issuer=TENANT_ISSUER, subject="o", email=test_user.email, email_trusted=True, name="")
    with pytest.raises(SsoError) as refused:
        sso_connections.admit(db, CONNECTION_ID, test_user, identity)
    assert refused.value.code == "sign_in_refused"
