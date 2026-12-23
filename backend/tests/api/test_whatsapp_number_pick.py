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

"Which number?": a WhatsApp signup that can be for several numbers offers
them, and connects only the one chosen from that same signup, once.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.models.organization import Organization
from app.repositories.channels import ChannelAccountRepository
from app.services import meta_signup_relay as relay
from app.services import whatsapp_number_pick as number_pick
from tests.api.test_meta_channels_api import BASE, client  # noqa: F401 (fixture)
from tests.api.test_whatsapp_signup_assets import number, token_info

ES = f"{BASE}/whatsapp/embedded-signup"
PICK = f"{BASE}/whatsapp/signup/number"
ASSETS = "app.api.channels.whatsapp_signup_assets"
TOKEN = "EAAG-business"


@pytest.fixture(autouse=True)
def meta(monkeypatch):
    monkeypatch.setattr(settings, "META_CONFIG_ID", "CFG1")
    monkeypatch.setattr("app.api.channels.meta.read_number_fields", AsyncMock(return_value=None))
    monkeypatch.setattr("app.services.whatsapp_number_pick.graph_get", AsyncMock(return_value=(True, {"name": "Acme"})))
    register = AsyncMock(return_value=(True, {}))
    monkeypatch.setattr("app.api.channels.meta.register_phone_number", register)
    monkeypatch.setattr("app.api.channels.meta.subscribe_app", AsyncMock(return_value=True))
    return register


def offer(client, numbers=None) -> dict:
    """A signup on a phone (no ids from Meta's window) whose token reaches two new numbers."""
    with patch("app.api.channels.meta.exchange_signup_code", AsyncMock(return_value=(True, {"access_token": TOKEN}))), \
         patch(f"{ASSETS}.debug_token", AsyncMock(return_value=(True, token_info("900", "901")))), \
         patch(f"{ASSETS}.graph_get", AsyncMock(side_effect=lambda path, *a, **k: (True, {"data": [
             n for n in (numbers or [number("111"), number("222")])
             if path.startswith("900") == (n["id"] == "111")]}))):
        response = client.post(ES, json={"code": "AQD"})
    assert response.status_code == 409, response.text
    return response.json()["detail"]["pick_number"]


class TestOffer:
    def test_lists_each_number_with_its_account_and_nothing_secret(self, client):
        offered = offer(client)
        assert [(n["id"], n["account"], n["status"]) for n in offered["numbers"]] == [
            ("111", "Acme", "ready"), ("222", "Acme", "ready")]
        assert TOKEN not in str(offered)

    def test_marks_numbers_already_connected_here_or_elsewhere(self, client, db, test_organization):
        repo = ChannelAccountRepository(db)
        repo.create_account(organization_id=test_organization.id, channel_type="whatsapp",
                            external_account_id="111", credentials={}, display_name="Ours")
        other = Organization(name="Other", domain=f"other-{uuid.uuid4().hex[:6]}.example")
        db.add(other)
        db.commit()
        repo.create_account(organization_id=other.id, channel_type="whatsapp",
                            external_account_id="222", credentials={}, display_name="Theirs")
        offered = offer(client)
        assert [n["status"] for n in offered["numbers"]] == ["connected", "elsewhere"]
        # Whose workspace it is isn't said
        assert "Other" not in str(offered) and "Theirs" not in str(offered)

    def test_marks_an_unverified_number_and_a_name_in_review(self, client):
        offered = offer(client, [number("111", verified="NOT_VERIFIED"),
                                 {**number("222"), "name_status": "PENDING_REVIEW"},
                                 number("223")])
        shown = {n["id"]: n for n in offered["numbers"]}
        assert shown["111"]["status"] == "not_verified"
        assert shown["222"]["name_in_review"] is True


class TestPick:
    def test_connects_the_chosen_number_from_that_signup(self, client, db, meta):
        offered = offer(client)
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "222"})
        assert response.status_code == 200, response.text
        account = ChannelAccountRepository(db).get_by_external_id("whatsapp", "222")
        assert account is not None
        credentials = ChannelAccountRepository(db).get_credentials(account)
        assert credentials["access_token"] == TOKEN and credentials["waba_id"] == "901"
        assert meta.await_args.args[0] == "222"

    def test_a_number_the_signup_never_offered_is_refused(self, client, db):
        offered = offer(client)
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "999"})
        assert response.status_code == 400
        assert response.json()["detail"] == number_pick.NOT_OFFERED
        assert ChannelAccountRepository(db).get_by_external_id("whatsapp", "999") is None

    def test_a_choice_not_kept_any_more_says_to_run_the_setup_again(self, client):
        response = client.post(PICK, json={"pick_id": str(uuid.uuid4()), "phone_number_id": "111"})
        assert response.status_code == 400
        assert response.json()["detail"] == number_pick.EXPIRED

    def test_an_expired_choice_says_to_run_the_setup_again(self, client):
        offered = offer(client)
        with patch("app.services.whatsapp_number_pick.peek_state", return_value=None):
            response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        assert response.status_code == 400
        assert response.json()["detail"] == number_pick.EXPIRED

    def test_another_workspace_cannot_take_the_choice(self, client, db, test_organization):
        offered = offer(client)
        other = Organization(name="Other", domain=f"other-{uuid.uuid4().hex[:6]}.example")
        db.add(other)
        db.commit()
        test_organization.id, own = other.id, test_organization.id
        try:
            response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        finally:
            test_organization.id = own
        assert response.status_code == 400
        assert response.json()["detail"] == number_pick.EXPIRED

    def test_the_same_choice_again_changes_nothing(self, client, meta):
        offered = offer(client)
        first = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        again = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
        # Registered once: a second tab doesn't ask Meta again
        assert meta.await_count == 1

    def test_the_choice_works_once(self, client, db):
        offered = offer(client)
        client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "222"})
        assert response.status_code == 409
        assert response.json()["detail"] == number_pick.USED
        assert ChannelAccountRepository(db).get_by_external_id("whatsapp", "222") is None

    def test_the_same_choice_while_another_view_still_connects_it_says_so(self, client):
        offered = offer(client)
        number_pick.store_state(number_pick._USED, offered["pick_id"], "111", only_new=True, ttl_seconds=60)
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        assert response.status_code == 409
        assert response.json()["detail"] == number_pick.CONNECTING

    def test_a_number_meta_never_verified_is_refused(self, client):
        offered = offer(client, [number("111", verified="NOT_VERIFIED"), number("222"), number("223")])
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        assert response.status_code == 400
        assert response.json()["detail"] == number_pick.UNVERIFIED

    def test_a_connect_that_failed_can_be_tried_again(self, client, db, monkeypatch):
        offered = offer(client)
        monkeypatch.setattr("app.api.channels.meta.check_channel_access",
                            lambda *a: (_ for _ in ()).throw(RuntimeError("db down")))
        with pytest.raises(RuntimeError):
            client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        monkeypatch.undo()
        monkeypatch.setattr(settings, "META_CONFIG_ID", "CFG1")
        monkeypatch.setattr("app.api.channels.meta.read_number_fields", AsyncMock(return_value=None))
        monkeypatch.setattr("app.api.channels.meta.register_phone_number", AsyncMock(return_value=(True, {})))
        monkeypatch.setattr("app.api.channels.meta.subscribe_app", AsyncMock(return_value=True))
        response = client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        assert response.status_code == 200, response.text

    def test_a_server_finished_signup_ends_connected_once_chosen(self, client, test_user, test_organization):
        offered = offer(client)
        state = str(uuid.uuid4())
        relay.register(state, str(test_user.id), finisher="whatsapp", organization_id=str(test_organization.id))
        relay.save_outcome(state, {"status": number_pick.PICK_NUMBER, **offered})
        number_pick.bind_state(offered["pick_id"], state)
        client.post(PICK, json={"pick_id": offered["pick_id"], "phone_number_id": "111"})
        outcome = relay.outcome_for(state)
        assert outcome["status"] == relay.CONNECTED and outcome["account"]["external_account_id"] == "111"
