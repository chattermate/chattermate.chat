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

Connecting an email inbox: forwarding or webhook, the forwarding test, its
status, how replies are sent, and who an address belongs to.
"""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — ensures routers are registered on the FastAPI app
from app.channels import email_hosting
from app.channels.email_hosting import NAME_RESERVED, NAME_TAKEN, AddressName, AddressNameUnavailable
from app.channels.email import smtp_config
from app.core.application import app
from app.core.auth import get_current_organization, get_current_user
from app.core.config import settings
from app.core.outbound_policy import OutboundTargetBlocked
from app.database import get_db
from app.models.organization import Organization
from app.repositories.channels import ChannelAccountRepository
from app.services import channel_limits

BASE = "/api/v1/channels/email"
HOSTED_SMTP = {"host": "email-smtp.example.com", "port": 587, "username": "u", "password": "p",
               "use_ssl": False, "require_tls": True}


DOMAIN = "in.example.chat"


class FakeHosting:
    """Names: 'support' is reserved, 'taken' is taken, and support@old.com
    had 'oldname' before. `raced` is taken between the check and the insert."""

    def __init__(self):
        self.allocated, self.released, self.checked = [], [], []
        self.raced = None

    def allocate(self, db, organization_id, account_id, label, name=None):
        if name and name == self.raced:
            raise AddressNameUnavailable(self._named(name, NAME_TAKEN))
        address = f"{name}@{DOMAIN}" if name else f"acme-{len(self.allocated):010d}@{DOMAIN}"
        self.allocated.append((organization_id, account_id, label, name))
        return address

    def check_name(self, db, organization_id, label, name, inbox_name=None):
        self.checked.append((label, name, inbox_name))
        if label == "support@old.com":
            return AddressName(name="oldname", address=f"oldname@{DOMAIN}", available=True, kept=True)
        name = name or (inbox_name or "").lower()
        reason = {"support": NAME_RESERVED, "taken": NAME_TAKEN}.get(name)
        return self._named(name, reason)

    def _named(self, name, reason=None):
        return AddressName(name=name, address=f"{name}@{DOMAIN}", available=reason is None, reason=reason,
                           message=f"{name} is {reason}." if reason else None,
                           suggestion=f"{name}-2" if reason else None)

    def release(self, db, account_id):
        self.released.append(account_id)

    def sending_config(self, organization_id, from_email):
        return {**HOSTED_SMTP, "from_email": from_email}


@pytest.fixture
def hosted():
    fake = FakeHosting()
    email_hosting.register(fake)
    yield fake
    email_hosting.register(None)


@pytest.fixture
def client(db, test_user, test_organization):
    async def override_user():
        return test_user

    async def override_org():
        return test_organization

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_current_organization] = override_org
    app.dependency_overrides[get_db] = override_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def other_org(db):
    org = Organization(name="Other", domain="other.test", timezone="UTC")
    db.add(org)
    db.commit()
    return org


def connect(client, **body):
    return client.post(BASE, json={"inbound_address": "Support@Acme.com", **body})


class TestConnect:
    def test_hosted_by_default_when_the_server_runs_it(self, client, hosted):
        r = connect(client)
        assert r.status_code == 200
        email = r.json()["email"]
        assert email["inbound_mode"] == "hosted"
        assert email["forward_address"].endswith("@in.example.chat")
        assert email["webhook_url"] is None
        assert email["state"] == "waiting" and email["address_verified"] is False
        assert email["send_mode"] == "hosted" and "Support@Acme.com" not in email["from_address"]
        assert hosted.allocated[0][2] == "support@acme.com"

    def test_webhook_by_default_without_hosting(self, client):
        email = connect(client).json()["email"]
        assert email["inbound_mode"] == "webhook" and email["forward_address"] is None
        assert "/webhooks/email/" in email["webhook_url"]
        # Platform sending: our address, the shop's name, replies to the shop
        assert email["send_mode"] == "platform"
        assert settings.FROM_EMAIL in email["from_address"] and email["reply_to"] == "support@acme.com"

    def test_hosted_refused_without_hosting(self, client):
        assert connect(client, inbound_mode="hosted").status_code == 400

    def test_reconnect_keeps_the_forwarding_address(self, client, hosted):
        first = connect(client).json()["email"]["forward_address"]
        assert connect(client).json()["email"]["forward_address"] == first
        assert len(hosted.allocated) == 1

    def test_reconnect_keeps_a_webhook_inbox_on_the_webhook(self, client, hosted):
        assert connect(client, inbound_mode="webhook").json()["email"]["inbound_mode"] == "webhook"
        email = connect(client).json()["email"]
        assert email["inbound_mode"] == "webhook" and email["forward_address"] is None
        assert hosted.allocated == []

    def test_switch_to_webhook_stops_sending_as_the_hosted_address(self, client, hosted):
        connect(client)
        email = connect(client, inbound_mode="webhook").json()["email"]
        assert email["send_mode"] == "platform" and email["reply_to"] == "support@acme.com"

    def test_unproven_claim_does_not_block_the_real_owner(self, client, db, other_org, test_organization):
        ChannelAccountRepository(db).create_account(
            organization_id=other_org.id, channel_type="email", external_account_id="support@acme.com",
            credentials={}, address_verified=False)
        assert connect(client).status_code == 200
        assert ChannelAccountRepository(db).get_org_account(test_organization.id, "email", "support@acme.com")

    def test_proven_address_of_another_org_is_refused(self, client, db, other_org):
        ChannelAccountRepository(db).create_account(
            organization_id=other_org.id, channel_type="email", external_account_id="support@acme.com",
            credentials={}, address_verified=True)
        assert connect(client).status_code == 409

    @pytest.mark.parametrize("fields,detail", [
        ({"smtp_port": 25}, "465, 587 or 2525"),
        ({"smtp_host": "smtp.acme.com/../x"}, "SMTP server"),
        ({"smtp_password": ""}, "required"),
    ])
    def test_own_smtp_is_validated(self, client, fields, detail):
        body = {"smtp_host": "smtp.acme.com", "smtp_port": 587, "smtp_username": "u", "smtp_password": "p", **fields}
        with patch("app.api.channels.email.validate_smtp") as validate:
            r = connect(client, **body)
        assert r.status_code == 400 and detail in r.json()["detail"]
        validate.assert_not_called()

    def test_private_smtp_host_is_refused(self, client):
        with patch("app.api.channels.email.validate_smtp", side_effect=OutboundTargetBlocked("x")):
            r = connect(client, smtp_host="smtp.acme.com", smtp_username="u", smtp_password="p")
        assert r.status_code == 400 and "public" in r.json()["detail"]

    def test_own_smtp_is_pinned_and_requires_tls(self, client, db, test_organization):
        with patch("app.api.channels.email.validate_smtp") as validate:
            r = connect(client, smtp_host="SMTP.Acme.com", smtp_username="u", smtp_password="p")
        assert r.status_code == 200 and r.json()["email"]["send_mode"] == "smtp"
        cfg = validate.call_args.args[0]
        assert cfg["pin"] is True and cfg["require_tls"] is True and cfg["host"] == "smtp.acme.com"
        account = ChannelAccountRepository(db).get_org_account(test_organization.id, "email", "support@acme.com")
        assert smtp_config(account)["require_tls"] is True


class TestAddressName:
    def test_no_hosting_no_check(self, client):
        assert client.get(f"{BASE}/address-name", params={"name": "acme"}).status_code == 404

    def test_a_name_is_checked(self, client, hosted):
        r = client.get(f"{BASE}/address-name", params={"inbound_address": "Support@Acme.com", "name": " taken "})
        assert r.status_code == 200
        assert r.json() == {"name": "taken", "address": f"taken@{DOMAIN}", "available": False, "kept": False, "suffixed": False,
                            "reason": "taken", "message": "taken is taken.", "suggestion": "taken-2"}
        assert hosted.checked[-1][:2] == ("support@acme.com", "taken")

    def test_no_name_asks_for_the_one_it_would_get(self, client, hosted, test_organization):
        r = client.get(f"{BASE}/address-name", params={"display_name": "Shopname"})
        assert r.json()["name"] == "shopname" and r.json()["available"] is True
        # Labelled by its address: the workspace's name, as replies use
        client.get(f"{BASE}/address-name", params={"display_name": "a@b.com"})
        assert hosted.checked[-1] == ("", None, test_organization.name)

    def test_a_connected_inbox_keeps_its_address(self, client, hosted):
        forward = connect(client).json()["email"]["forward_address"]
        r = client.get(f"{BASE}/address-name", params={"inbound_address": "support@acme.com", "name": "other"})
        assert r.json()["address"] == forward and r.json()["kept"] is True and r.json()["available"] is True


class TestConnectWithAName:
    def test_the_chosen_name_is_issued(self, client, hosted):
        r = connect(client, address_name="acmeshop")
        assert r.status_code == 200 and r.json()["email"]["forward_address"] == f"acmeshop@{DOMAIN}"
        assert hosted.allocated[0][3] == "acmeshop"

    @pytest.mark.parametrize("name,status,detail", [
        ("taken", 409, "taken is taken. Try taken-2."),
        ("support", 400, "support is reserved. Try support-2."),
    ])
    def test_an_unavailable_name_is_refused_and_nothing_is_stored(self, client, db, hosted, test_organization,
                                                                    name, status, detail):
        r = connect(client, address_name=name)
        assert r.status_code == status and r.json()["detail"] == detail
        assert ChannelAccountRepository(db).list_by_org(test_organization.id, "email") == []
        assert hosted.allocated == []

    def test_a_name_taken_a_moment_ago_refuses_and_leaves_no_inbox(self, client, db, hosted, test_organization):
        hosted.raced = "acmeshop"
        r = connect(client, address_name="acmeshop")
        assert r.status_code == 409 and r.json()["detail"] == "acmeshop is taken. Try acmeshop-2."
        assert ChannelAccountRepository(db).list_by_org(test_organization.id, "email") == []
        # Trying again with the suggestion connects
        assert connect(client, address_name="acmeshop-2").json()["email"]["forward_address"] == f"acmeshop-2@{DOMAIN}"

    def test_a_reconnected_support_address_passes_with_its_earlier_address(self, client, hosted):
        r = client.post(BASE, json={"inbound_address": "support@old.com", "address_name": "taken"})
        assert r.status_code == 200
        # The hosting gives the earlier address back over the chosen name
        assert hosted.checked[-1][:2] == ("support@old.com", "taken")

    def test_an_inbox_with_an_address_ignores_a_new_name(self, client, hosted):
        first = connect(client).json()["email"]["forward_address"]
        r = connect(client, address_name="taken")
        assert r.status_code == 200 and r.json()["email"]["forward_address"] == first
        assert len(hosted.allocated) == 1

    def test_a_webhook_inbox_ignores_the_name(self, client, hosted):
        r = connect(client, inbound_mode="webhook", address_name="taken")
        assert r.status_code == 200 and r.json()["email"]["forward_address"] is None

    def test_a_long_name_is_refused(self, client, hosted):
        assert connect(client, address_name="x" * 65).status_code == 422


class TestInboxLimit:
    """The plan's max_email_inboxes caps NEW inboxes only: another address
    is refused at the cap, and an inbox the org already has can be saved again."""

    @pytest.fixture
    def cap(self, monkeypatch):
        def set_cap(value):
            monkeypatch.setattr(channel_limits, "feature_limit", lambda db, org, key: value)
        return set_cap

    def test_another_inbox_connects_under_the_cap(self, client, db, cap, test_organization):
        cap(2)
        assert connect(client).status_code == 200
        assert client.post(BASE, json={"inbound_address": "sales@acme.com"}).status_code == 200
        assert len(ChannelAccountRepository(db).list_by_org(test_organization.id, "email")) == 2

    def test_an_inbox_past_the_cap_is_refused_and_nothing_is_stored(self, client, db, cap, test_organization):
        cap(1)
        connect(client)
        r = client.post(BASE, json={"inbound_address": "sales@acme.com"})

        assert r.status_code == 403
        assert r.json()["detail"] == "Your plan includes 1 email inbox. Upgrade to connect another."
        assert [a.external_account_id for a in
                ChannelAccountRepository(db).list_by_org(test_organization.id, "email")] == ["support@acme.com"]

    def test_an_inbox_at_the_cap_can_still_be_saved_again(self, client, cap):
        cap(1)
        connect(client)
        assert connect(client, inbound_mode="webhook").status_code == 200

    def test_a_disconnected_inbox_frees_its_place(self, client, cap):
        cap(1)
        first = connect(client).json()["id"]
        assert client.delete(f"{BASE}/{first}").status_code in (200, 204)
        assert client.post(BASE, json={"inbound_address": "sales@acme.com"}).status_code == 200


class TestCheckAndStatus:
    def test_check_sends_a_test_to_the_support_address(self, client):
        account_id = connect(client).json()["id"]
        with patch("app.api.channels.email.send_check", AsyncMock()) as send:
            r = client.post(f"{BASE}/{account_id}/check")
        assert r.status_code == 200 and r.json()["sent_to"] == "support@acme.com"
        assert send.call_args.args[0] == "support@acme.com"
        assert send.call_args.args[1].startswith("cm-check-")
        status = client.get(f"{BASE}/{account_id}/status").json()
        assert status["check"]["expires_at"]

    def test_check_rate_limited(self, client):
        account_id = connect(client).json()["id"]
        with patch("app.api.channels.email.send_check", AsyncMock()):
            codes = [client.post(f"{BASE}/{account_id}/check").status_code for _ in range(6)]
        assert codes[-1] == 429 and set(codes[:-1]) == {200}

    def test_check_send_failure_is_reported(self, client):
        account_id = connect(client).json()["id"]
        with patch("app.api.channels.email.send_check", AsyncMock(side_effect=OSError("down"))):
            r = client.post(f"{BASE}/{account_id}/check")
        assert r.status_code == 502
        assert r.json()["detail"] == "We couldn't send the test email. Try again in a minute."

    def test_status_of_another_orgs_inbox_is_hidden(self, client, db, other_org):
        account = ChannelAccountRepository(db).create_account(
            organization_id=other_org.id, channel_type="email", external_account_id="x@other.test", credentials={})
        assert client.get(f"{BASE}/{account.id}/status").status_code == 404
        assert client.post(f"{BASE}/{account.id}/check").status_code == 404


class TestSendingAndDisconnect:
    def test_switch_to_own_smtp_and_back(self, client, hosted):
        account_id = connect(client).json()["id"]
        with patch("app.api.channels.email.validate_smtp"):
            r = client.put(f"{BASE}/{account_id}/sending", json={
                "mode": "smtp", "smtp_host": "smtp.acme.com", "smtp_username": "u", "smtp_password": "p"})
        assert r.json()["email"]["send_mode"] == "smtp"
        assert r.json()["email"]["from_address"] == "support@acme.com"
        r = client.put(f"{BASE}/{account_id}/sending", json={"mode": "default"})
        assert r.json()["email"]["send_mode"] == "hosted"

    def test_smtp_mode_needs_a_server(self, client):
        account_id = connect(client).json()["id"]
        assert client.put(f"{BASE}/{account_id}/sending", json={"mode": "smtp"}).status_code == 400

    def test_disconnect_retires_the_forwarding_address(self, client, hosted):
        account_id = connect(client).json()["id"]
        assert client.delete(f"{BASE}/{account_id}").status_code == 200
        assert [str(a) for a in hosted.released] == [account_id]

    def test_a_failed_disconnect_is_reported(self, client, hosted):
        account_id = connect(client).json()["id"]
        with patch.object(ChannelAccountRepository, "delete", return_value=False):
            r = client.delete(f"{BASE}/{account_id}")
        assert r.status_code == 500
        assert r.json()["detail"] == "We couldn't disconnect it. Try again."
        assert client.get(f"{BASE}/{account_id}/webhook-url").status_code == 200


def test_hosted_sending_uses_the_forwarding_address(db, test_organization, hosted):
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="email", external_account_id="support@acme.com",
        credentials={}, display_name="Acme", settings={"inbound_mode": "hosted", "forward_address": "acme-1@in.example.chat"})
    cfg = smtp_config(account)
    assert cfg["from_email"] == "acme-1@in.example.chat" and cfg["from_name"] == "Acme"
    assert "reply_to" not in cfg


def test_replies_carry_the_organizations_name_when_the_inbox_is_labelled_by_its_address(db, test_organization):
    """Inboxes are labelled with their address by default: replies then go
    out under the organization's name, never a bare or second address."""
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="email", external_account_id="support@acme.com",
        credentials={}, display_name="support@acme.com")
    assert smtp_config(account)["from_name"] == test_organization.name
    test_organization.name = "ops@acme.com"
    db.commit()
    assert smtp_config(account)["from_name"] is None
