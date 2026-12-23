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

The dashboard's one-click logins as the server finishes them (api/channels/meta_signup_finishers).
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api.channels import meta_signup_finishers as finishers
from app.models.schemas.channel import MessengerPageOut, MessengerSignupPagesOut
from app.services import meta_signup_relay as relay
from app.services.meta_signup_finish import SignupLogin

pytestmark = pytest.mark.asyncio

CALLBACK = "https://app.example.com/meta-oauth-callback.html"
ORG = SimpleNamespace(id="org-1")
ACCOUNT = SimpleNamespace(id="acc-1")


@pytest.fixture(autouse=True)
def account_out(monkeypatch):
    monkeypatch.setattr(finishers, "to_account_out",
                        lambda db, account: MagicMock(model_dump=lambda **kw: {"id": account.id}))


def login(params=None, session=None):
    return SignupLogin(organization=ORG, code="CODE", redirect_uri=CALLBACK,
                       params={"redirect_uri": CALLBACK, **(params or {})}, session=session or {})


@pytest.fixture
def whatsapp(monkeypatch):
    connect = AsyncMock(return_value=ACCOUNT)
    monkeypatch.setattr(finishers, "complete_whatsapp_signup", connect)
    return connect


def sent(connect):
    return connect.await_args.args[2].model_dump(exclude_none=True)


async def test_whatsapp_reads_the_number_from_the_signup(whatsapp):
    assert await finishers.finish_whatsapp(None, login()) == {
        "status": relay.CONNECTED, "account": {"id": "acc-1"}}
    assert sent(whatsapp) == {"code": "CODE", "redirect_uri": CALLBACK}


async def test_whatsapp_uses_the_number_meta_s_window_named(whatsapp):
    await finishers.finish_whatsapp(None, login(session={"waba_id": "1", "phone_number_id": "2"}))
    assert sent(whatsapp) == {"code": "CODE", "redirect_uri": CALLBACK, "waba_id": "1", "phone_number_id": "2"}


async def test_a_whatsapp_reconnect_brings_back_its_own_number(whatsapp):
    await finishers.finish_whatsapp(None, login({"reconnect": "PN1"}))
    assert sent(whatsapp)["phone_number_id"] == "PN1"


async def test_a_whatsapp_reconnect_refuses_another_number(whatsapp):
    outcome = await finishers.finish_whatsapp(None, login(
        {"reconnect": "PN1", "reconnect_name": "Acme"}, session={"waba_id": "1", "phone_number_id": "PN2"}))
    assert outcome == {"status": relay.FAILED, "error": finishers.different_number("Acme")}
    whatsapp.assert_not_awaited()


async def test_instagram_connects_the_account_that_signed_in(monkeypatch):
    connect = AsyncMock(return_value=ACCOUNT)
    monkeypatch.setattr(finishers, "complete_instagram_login", connect)
    assert (await finishers.finish_instagram(None, login()))["status"] == relay.CONNECTED
    assert connect.await_args.args[2].model_dump(exclude_none=True) == {"code": "CODE", "redirect_uri": CALLBACK}


def pages(*ids, notice=None):
    return MessengerSignupPagesOut(pages=[MessengerPageOut(id=i, name=f"Page {i}") for i in ids],
                                   signup_token="SEALED", unavailable_notice=notice)


@pytest.fixture
def messenger(monkeypatch):
    def setup(found):
        monkeypatch.setattr(finishers, "messenger_signup_pages", AsyncMock(return_value=found))
        connect = AsyncMock(return_value=ACCOUNT)
        monkeypatch.setattr(finishers, "connect_signup_page", connect)
        return connect
    return setup


async def test_messenger_connects_the_only_page(messenger):
    connect = messenger(pages("P1"))
    assert (await finishers.finish_messenger(None, login()))["status"] == relay.CONNECTED
    assert connect.await_args.args[2].model_dump(exclude_none=True) == {"signup_token": "SEALED", "page_id": "P1"}


@pytest.mark.parametrize("found", [pages("P1", "P2"), pages("P1", notice="Page X needs a role"), pages()])
async def test_messenger_lets_the_page_choose_otherwise(messenger, found):
    connect = messenger(found)
    outcome = await finishers.finish_messenger(None, login())
    assert outcome["status"] == finishers.PICK_PAGE
    assert outcome["signup_token"] == "SEALED"
    assert [page["id"] for page in outcome["pages"]] == [page.id for page in found.pages]
    connect.assert_not_awaited()


async def test_a_messenger_reconnect_connects_its_page_among_several(messenger):
    connect = messenger(pages("P1", "P2"))
    await finishers.finish_messenger(None, login({"reconnect": "P2"}))
    assert connect.await_args.args[2].page_id == "P2"


async def test_a_messenger_reconnect_without_its_page_fails(messenger):
    connect = messenger(pages("P1"))
    outcome = await finishers.finish_messenger(None, login({"reconnect": "P9", "reconnect_name": "Acme"}))
    assert outcome == {"status": relay.FAILED,
                       "error": "That login didn't include Acme. Sign in again and select that Page to reconnect it."}
    connect.assert_not_awaited()


async def test_a_messenger_reconnect_whose_page_was_left_out_shows_why(messenger):
    connect = messenger(pages("P1", notice="Page Acme needs a role"))
    outcome = await finishers.finish_messenger(None, login({"reconnect": "P9"}))
    assert outcome == {"status": finishers.PICK_PAGE, "pages": [], "signup_token": "SEALED",
                       "unavailable_notice": "Page Acme needs a role"}
    connect.assert_not_awaited()
