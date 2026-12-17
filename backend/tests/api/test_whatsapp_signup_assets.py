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

WhatsApp Embedded Signup when the browser never heard which number was set up:
on phones Meta's message about it is often lost, so the server reads it from
the signup's own token.
"""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api.channels.whatsapp_signup_assets import (
    NO_ACCOUNT, NO_NUMBER, NOT_ON_ACCOUNT, WABA_GRANT_SCOPE, SeveralNumbers, pick_signup_number,
)
from app.channels.meta_base import granted_target_ids
from app.core.config import settings
from app.repositories.channels import ChannelAccountRepository
from tests.api.test_meta_channels_api import BASE, client  # noqa: F401 (fixture)

ES = f"{BASE}/whatsapp/embedded-signup"
CALLBACK = "https://app.example.com/meta-oauth-callback.html"
ASSETS = "app.api.channels.whatsapp_signup_assets"


def number(number_id: str, digits: str = "1555", verified: str = "VERIFIED") -> dict:
    return {"id": number_id, "display_phone_number": digits, "verified_name": "Acme",
            "code_verification_status": verified}


def token_info(*waba_ids: str) -> dict:
    return {"granular_scopes": [
        {"scope": "whatsapp_business_messaging", "target_ids": ["IGNORED"]},
        {"scope": "whatsapp_business_management", "target_ids": list(waba_ids)},
    ]}


class TestGrantedAccounts:
    def test_reads_only_the_management_grant_in_order_without_repeats(self):
        info = {"granular_scopes": [
            {"scope": "whatsapp_business_management", "target_ids": ["W2", "W1"]},
            {"scope": "business_management", "target_ids": ["B1"]},
            {"scope": "whatsapp_business_management", "target_ids": ["W1", 7]},
        ]}
        assert granted_target_ids(info, WABA_GRANT_SCOPE) == ["W2", "W1", "7"]

    def test_a_token_without_grants_names_none(self):
        assert granted_target_ids({}, WABA_GRANT_SCOPE) == []
        assert granted_target_ids({"granular_scopes": None}, WABA_GRANT_SCOPE) == []


class TestPickNumber:
    never = staticmethod(lambda _number: False)

    def test_a_named_number_must_be_among_them(self):
        found = [("W1", number("P1")), ("W1", number("P2"))]
        assert pick_signup_number(found, "P2", self.never) == ("W1", number("P2"))
        with pytest.raises(HTTPException) as refused:
            pick_signup_number(found, "P9", self.never)
        assert refused.value.detail == NOT_ON_ACCOUNT

    def test_the_only_number_is_the_one(self):
        assert pick_signup_number([("W1", number("P1"))], None, self.never) == ("W1", number("P1"))

    def test_none_is_an_unfinished_signup(self):
        with pytest.raises(HTTPException) as refused:
            pick_signup_number([], None, self.never)
        assert refused.value.detail == NO_NUMBER

    def test_numbers_already_connected_are_set_aside(self):
        found = [("W1", number("OLD")), ("W2", number("NEW"))]
        picked = pick_signup_number(found, None, lambda n: n["id"] == "OLD")
        assert picked == ("W2", number("NEW"))

    def test_several_new_numbers_are_never_guessed_between(self):
        found = [("W1", number("P1")), ("W2", number("P2"))]
        with pytest.raises(SeveralNumbers) as several:
            pick_signup_number(found, None, self.never)
        assert several.value.found == found

    def test_a_number_meta_never_verified_is_left_over_not_the_new_one(self):
        found = [("W1", number("STALE", verified="NOT_VERIFIED")), ("W1", number("NEW"))]
        assert pick_signup_number(found, None, self.never) == ("W1", number("NEW"))

    def test_an_old_verification_still_counts(self):
        found = [("W1", number("OLD")), ("W1", number("NEW", verified="EXPIRED"))]
        assert pick_signup_number(found, None, lambda n: n["id"] == "OLD")[1]["id"] == "NEW"

    def test_every_number_already_connected_is_a_reconnect_to_choose(self):
        found = [("W1", number("P1")), ("W1", number("P2"))]
        with pytest.raises(SeveralNumbers):
            pick_signup_number(found, None, lambda _n: True)


class TestSignupWithoutTheBrowsersIds:
    @pytest.fixture(autouse=True)
    def enabled(self, monkeypatch):
        monkeypatch.setattr(settings, "META_CONFIG_ID", "CFG1")
        monkeypatch.setattr("app.api.channels.meta.read_number_fields", AsyncMock(return_value=None))

    def _signup(self, client, payload: dict, *, info: dict, numbers: list[dict]):
        exchange = AsyncMock(return_value=(True, {"access_token": "EAAG-business"}))
        listing = AsyncMock(return_value=(True, {"data": numbers}))
        with patch("app.api.channels.meta.exchange_signup_code", exchange), \
             patch(f"{ASSETS}.debug_token", AsyncMock(return_value=(True, info))), \
             patch(f"{ASSETS}.graph_get", listing), \
             patch("app.api.channels.meta.register_phone_number", AsyncMock(return_value=(True, {}))), \
             patch("app.api.channels.meta.subscribe_app", AsyncMock(return_value=True)):
            response = client.post(ES, json=payload)
        return response, exchange, listing

    def test_the_number_is_read_from_the_accounts_the_signup_granted(self, client, db):
        response, exchange, listing = self._signup(
            client, {"code": "AQD", "redirect_uri": CALLBACK}, info=token_info("WABA9"), numbers=[number("PN555")])

        assert response.status_code == 200
        # The code from our own popup is bound to its callback
        exchange.assert_awaited_once_with("AQD", redirect_uri=CALLBACK)
        assert listing.await_args.args[0] == "WABA9/phone_numbers"
        credentials = ChannelAccountRepository(db).get_credentials(
            ChannelAccountRepository(db).get_by_external_id("whatsapp", "PN555"))
        assert credentials["waba_id"] == "WABA9"

    def test_an_account_named_without_its_number_is_still_read_with_the_token(self, client):
        response, _, listing = self._signup(
            client, {"code": "AQD", "waba_id": "WABA9"}, info=token_info(), numbers=[number("PN555")])
        assert response.status_code == 200
        assert listing.await_args.args[:2] == ("WABA9/phone_numbers", "EAAG-business")

    def test_a_signup_that_shared_no_account_says_so(self, client):
        response, _, _ = self._signup(client, {"code": "AQD"}, info={"granular_scopes": []}, numbers=[])
        assert response.status_code == 400
        assert response.json()["detail"] == NO_ACCOUNT

    def test_several_new_numbers_are_offered_to_choose_from(self, client):
        with patch("app.services.whatsapp_number_pick.graph_get", AsyncMock(return_value=(True, {"name": "Acme Ltd"}))):
            response, _, _ = self._signup(
                client, {"code": "AQD"}, info=token_info("WABA9"), numbers=[number("P1"), number("P2")])
        assert response.status_code == 409
        offered = response.json()["detail"]["pick_number"]
        assert [n["id"] for n in offered["numbers"]] == ["P1", "P2"]
        assert offered["numbers"][0] == {"id": "P1", "number": "1555", "name": "Acme", "account": "Acme Ltd",
                                         "status": "ready", "name_in_review": False}
        # Nothing secret reaches the page
        assert "EAAG-business" not in response.text

    def test_a_refused_code_says_to_run_the_setup_again(self, client):
        exchange = AsyncMock(return_value=(False, {"error": {"message": "This authorization code has been used."}}))
        with patch("app.api.channels.meta.exchange_signup_code", exchange):
            response = client.post(ES, json={"code": "AQD"})
        assert response.status_code == 400
        assert response.json()["detail"] == "That sign-in expired or was already used. Run the setup again."
