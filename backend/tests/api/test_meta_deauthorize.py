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


import base64
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — ensures routers are registered on the FastAPI app
from app.core.application import app
from app.core.auth import get_current_organization, get_current_user
from app.core.config import settings
from app.database import get_db
from app.models.organization import Organization
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import META_LOGIN_SETTING, needs_reconnect
from app.services import channel_send_problems

URL = "/api/v1/webhooks/meta/deauthorize"
CONNECT = "/api/v1/channels/meta"
META_SECRET = "test-meta-secret"
IG_SECRET = "test-instagram-secret"
CONNECTED_AT = 1_700_000_000
REMOVED_AT = CONNECTED_AT + 60


@pytest.fixture
def client(db, test_user, test_organization, monkeypatch):
    for name, value in {"META_APP_ID": "OUR_APP", "META_APP_SECRET": META_SECRET,
                        "META_MESSENGER_CONFIG_ID": "MCFG", "INSTAGRAM_APP_ID": "IGAPP",
                        "INSTAGRAM_APP_SECRET": IG_SECRET, "SIGNUP_ALLOWED_EMAILS": ""}.items():
        monkeypatch.setattr(settings, name, value)
    app.dependency_overrides[get_current_user] = lambda: test_user
    app.dependency_overrides[get_current_organization] = lambda: test_organization
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def emails(monkeypatch):
    sent = []

    async def email_access_lost(organization_id, account_id):
        sent.append(account_id)

    monkeypatch.setattr(channel_send_problems, "email_access_lost", email_access_lost)
    return sent


@pytest.fixture
def connect(db, test_organization):
    def _connect(external_id="PAGE1", channel="messenger", user_id="FB-USER", at=CONNECTED_AT, org=None):
        return ChannelAccountRepository(db).create_account(
            organization_id=(org or test_organization).id, channel_type=channel,
            external_account_id=external_id, credentials={"access_token": "t"},
            settings={META_LOGIN_SETTING: {"user_id": user_id, "at": at}} if user_id else None)
    return _connect


@pytest.fixture
def other_org(db):
    org = Organization(name="Other", domain="other.test")
    db.add(org)
    db.commit()
    return org


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(secret=META_SECRET, **fields):
    data = {"algorithm": "HMAC-SHA256", "issued_at": REMOVED_AT, "user_id": "FB-USER", **fields}
    return sign_raw(json.dumps({k: v for k, v in data.items() if v is not None}).encode(), secret)


def sign_raw(payload: bytes, secret=META_SECRET):
    encoded = b64(payload)
    return f"{b64(hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest())}.{encoded}"


def post(client, signed_request):
    return client.post(URL, data={"signed_request": signed_request})


class TestDeauthorize:
    def test_flags_the_account_and_tells_the_owner_once(self, client, connect, emails):
        account = connect()
        for _ in range(2):
            assert post(client, sign()).status_code == 200
        assert needs_reconnect(account)
        assert "Facebook" in account.settings["auth_failure"]["error"]
        assert emails == [account.id]

    def test_flags_every_account_the_person_connected_and_no_one_elses(
            self, client, connect, other_org, emails):
        """One login can serve several organizations: removing the app ends
        all of them. Another person's accounts are untouched."""
        mine = connect("PAGE1")
        mine_elsewhere = connect("PAGE2", org=other_org)
        theirs = connect("PAGE3", user_id="SOMEONE-ELSE", org=other_org)
        unknown = connect("PAGE4", user_id=None)
        assert post(client, sign()).status_code == 200
        assert [needs_reconnect(a) for a in (mine, mine_elsewhere, theirs, unknown)] == [True, True, False, False]
        assert set(emails) == {mine.id, mine_elsewhere.id}

    def test_an_unknown_person_is_acknowledged(self, client, connect, emails):
        account = connect()
        assert post(client, sign(user_id="STRANGER")).status_code == 200
        assert not needs_reconnect(account)
        assert emails == []

    def test_a_disabled_account_is_left_alone(self, client, db, connect, emails):
        account = connect()
        ChannelAccountRepository(db).set_active(account, False)
        post(client, sign())
        assert not needs_reconnect(account)

    def test_a_late_callback_leaves_a_reconnected_account_alone(self, client, connect):
        account = connect(at=REMOVED_AT + 1)
        assert post(client, sign()).status_code == 200
        assert not needs_reconnect(account)

    def test_an_account_reconnected_another_way_meanwhile_is_left_alone(self, client, db, connect, monkeypatch):
        """Reconnected with a pasted token after the callback found the account."""
        account = connect()
        find = ChannelAccountRepository.list_connected_by

        def find_then_reconnect(repo, *args):
            accounts = find(repo, *args)
            repo.set_meta_login(account, None)
            return accounts

        monkeypatch.setattr(ChannelAccountRepository, "list_connected_by", find_then_reconnect)
        post(client, sign())
        assert not needs_reconnect(account)

    def test_without_a_time_the_removal_is_current(self, client, connect):
        account = connect()
        post(client, sign(issued_at=None))
        assert needs_reconnect(account)

    @pytest.mark.parametrize("user_id", ["IG-SCOPED", "17841400"])
    def test_instagram_by_the_persons_id_or_the_accounts(self, client, connect, user_id):
        account = connect("17841400", channel="instagram", user_id="IG-SCOPED")
        assert post(client, sign(secret=IG_SECRET, user_id=user_id)).status_code == 200
        assert "Instagram" in account.settings["auth_failure"]["error"]

    def test_an_instagram_account_not_connected_by_login_is_left_alone(self, client, connect):
        account = connect("17841400", channel="instagram", user_id=None)
        post(client, sign(secret=IG_SECRET, user_id="17841400"))
        assert not needs_reconnect(account)

    def test_an_id_counts_only_for_the_app_that_signed_it(self, client, connect):
        page, instagram = connect(), connect("17841400", channel="instagram")
        post(client, sign(secret=IG_SECRET))
        assert (needs_reconnect(page), needs_reconnect(instagram)) == (False, True)

    def test_a_customers_own_app_cannot_flag_anyone(self, client, db, test_organization, connect):
        account = connect()
        ChannelAccountRepository(db).create_account(
            organization_id=test_organization.id, channel_type="messenger", external_account_id="OWN",
            credentials={"access_token": "t", "app_secret": "customer-secret"},
            settings={"meta_app_id": "CUSTOMER_APP"})
        assert post(client, sign(secret="customer-secret")).status_code == 403
        assert not needs_reconnect(account)

    @pytest.mark.parametrize("bad", [
        "", "abc", ".", "abc.", ".abc", "a.b.c", "é.é", "A.A",
        sign(secret="wrong"),
        sign(user_id=None),
        sign(algorithm="none"),
        sign(algorithm=None),
        sign_raw(b"not json"), sign_raw(b"[]"), sign_raw(b"\xff\xfe"),
        sign().split(".")[0] + "." + b64(b'{"algorithm":"HMAC-SHA256","user_id":"FB-USER"}'),
    ])
    def test_a_bad_request_is_refused(self, client, connect, bad):
        account = connect()
        assert post(client, bad).status_code == 403
        assert not needs_reconnect(account)

    def test_no_form_is_refused(self, client):
        assert client.post(URL, json={"signed_request": sign()}).status_code == 403

    def test_without_app_secrets_nothing_is_accepted(self, client, monkeypatch):
        monkeypatch.setattr(settings, "META_APP_SECRET", "")
        monkeypatch.setattr(settings, "INSTAGRAM_APP_SECRET", "")
        assert post(client, sign(secret="")).status_code == 403


class TestRememberingWhoConnected:
    PAGES = [{"id": "PAGE1", "name": "Acme", "access_token": "EAAG-page1"}]
    PERSON = (True, {"type": "USER", "user_id": "FB-USER"})

    def _connect_page(self, client, token_info=PERSON):
        module = "app.api.channels.meta"
        with patch(f"{module}.exchange_signup_code", AsyncMock(return_value=(True, {"access_token": "U"}))), \
             patch(f"{module}.exchange_for_long_lived_token", AsyncMock(return_value=(False, {}))), \
             patch(f"{module}.graph_list_all", AsyncMock(return_value=(True, self.PAGES))), \
             patch(f"{module}.debug_token", AsyncMock(return_value=token_info)), \
             patch(f"{module}.subscribe_app", AsyncMock(return_value=True)):
            listed = client.post(f"{CONNECT}/messenger/signup/pages", json={
                "code": "c", "redirect_uri": "https://app.test/meta-oauth-callback.html"})
            assert "FB-USER" not in listed.text
            r = client.post(f"{CONNECT}/messenger/signup/connect", json={
                "signup_token": listed.json()["signup_token"], "page_id": "PAGE1"})
        assert r.status_code == 200

    def _connect_instagram(self, client, profile):
        module = "app.api.channels.meta"
        with patch(f"{module}.exchange_instagram_code", AsyncMock(
                return_value=(True, {"access_token": "S", "user_id": "LOGIN-ID"}))), \
             patch(f"{module}.exchange_instagram_long_lived", AsyncMock(return_value=(False, {}))), \
             patch(f"{module}.graph_get", AsyncMock(return_value=profile)), \
             patch(f"{module}.subscribe_instagram_app", AsyncMock(return_value=True)):
            assert client.post(f"{CONNECT}/instagram/login/connect", json={
                "code": "c", "redirect_uri": "https://app.test/meta-oauth-callback.html"}).status_code == 200

    def _login(self, db, channel, external_id):
        account = ChannelAccountRepository(db).get_by_external_id(channel, external_id)
        return (account.settings or {}).get(META_LOGIN_SETTING)

    def test_a_messenger_login(self, client, db):
        before = int(time.time())
        self._connect_page(client)
        login = self._login(db, "messenger", "PAGE1")
        assert login["user_id"] == "FB-USER"
        assert before <= login["at"] <= time.time()

    def test_removing_the_app_after_connecting_flags_the_page(self, client, db):
        self._connect_page(client)
        post(client, sign(issued_at=int(time.time()) + 1))
        assert needs_reconnect(ChannelAccountRepository(db).get_by_external_id("messenger", "PAGE1"))

    def test_reconnecting_replaces_the_login_and_clears_the_flag(self, client, db, connect):
        account = connect(user_id="FORMER-ADMIN")
        post(client, sign(user_id="FORMER-ADMIN"))
        self._connect_page(client)
        db.refresh(account)
        assert not needs_reconnect(account)
        assert account.settings[META_LOGIN_SETTING]["user_id"] == "FB-USER"
        post(client, sign(user_id="FORMER-ADMIN"))
        post(client, sign())  # the removal was before this login
        assert not needs_reconnect(account)

    @pytest.mark.parametrize("token_info", [
        (True, {"type": "SYSTEM_USER", "user_id": "SYS"}), (True, {"type": "USER"}), (False, {})])
    def test_a_login_with_no_person_forgets_the_last_one(self, client, db, connect, token_info):
        connect()
        self._connect_page(client, token_info)
        assert self._login(db, "messenger", "PAGE1") is None

    def test_a_pasted_token_forgets_the_last_login(self, client, db, connect):
        connect()
        module = "app.api.channels.meta"
        with patch("app.services.meta_own_app.graph_get", AsyncMock(return_value=(True, {"id": "OUR_APP"}))), \
             patch(f"{module}.debug_token", AsyncMock(return_value=(True, {
                 "type": "PAGE", "profile_id": "PAGE1", "is_valid": True}))), \
             patch(f"{module}.graph_get", AsyncMock(return_value=(False, {}))), \
             patch(f"{module}.subscribe_app", AsyncMock(return_value=True)):
            assert client.post(f"{CONNECT}/messenger", json={
                "page_id": "PAGE1", "page_access_token": "EAAG-x"}).status_code == 200
        assert self._login(db, "messenger", "PAGE1") is None

    def test_an_instagram_login_keeps_the_persons_id_for_our_app(self, client, db):
        self._connect_instagram(client, (True, {"id": "IG-SCOPED", "user_id": "17841400", "username": "acme"}))
        assert self._login(db, "instagram", "17841400")["user_id"] == "IG-SCOPED"

    def test_an_instagram_login_with_no_profile_keeps_the_logins_id(self, client, db):
        self._connect_instagram(client, (False, {}))
        assert self._login(db, "instagram", "LOGIN-ID")["user_id"] == "LOGIN-ID"
