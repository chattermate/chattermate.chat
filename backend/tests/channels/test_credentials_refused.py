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

Each channel's own way of saying "these credentials no longer work" flags the
account for reconnecting; any other refusal is about the one message.
"""

import json
import smtplib
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.channels.email import EmailAdapter
from app.channels.line import LineAdapter
from app.channels.slack import SlackAdapter
from app.channels.sms.base import get_provider
from app.channels.telegram import TelegramAdapter
from app.core.security import encrypt_api_key


def _conversation():
    return MagicMock(external_conversation_id="C1", extra={"subject": "Hi"})


@pytest.mark.asyncio
@pytest.mark.parametrize("answer, refused", [
    ({"ok": False, "error_code": 401, "description": "Unauthorized"}, True),
    ({"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}, False),
])
async def test_telegram(monkeypatch, answer, refused):
    monkeypatch.setattr("app.channels.telegram._call_api", AsyncMock(return_value=answer))
    monkeypatch.setattr(TelegramAdapter, "_bot_token", lambda *_: "tok")
    result = await TelegramAdapter().send_text(MagicMock(), _conversation(), "hi")
    assert (result.ok, result.auth_failed) == (False, refused)


@pytest.mark.asyncio
@pytest.mark.parametrize("status, refused", [(401, True), (429, False), (400, False)])
async def test_line(monkeypatch, status, refused):
    monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_access_token": "tok"})
    monkeypatch.setattr("app.channels.line.line_reply_tokens.take", AsyncMock(return_value=None))
    post = AsyncMock(return_value=httpx.Response(status, json={"message": "no"}))
    monkeypatch.setattr("app.channels.line._get_http_client", lambda: MagicMock(post=post))
    result = await LineAdapter().send_text(MagicMock(), _conversation(), "hi")
    assert (result.ok, result.auth_failed) == (False, refused)


@pytest.mark.asyncio
@pytest.mark.parametrize("error, refused", [
    ("token_revoked", True), ("account_inactive", True), ("invalid_auth", True),
    ("channel_not_found", False), ("not_in_channel", False),
])
async def test_slack(monkeypatch, error, refused):
    monkeypatch.setattr("app.channels.slack.slack_api", AsyncMock(return_value={"ok": False, "error": error}))
    monkeypatch.setattr(SlackAdapter, "_access_token", staticmethod(lambda a: "tok"))
    result = await SlackAdapter().send_text(MagicMock(), _conversation(), "hi")
    assert (result.ok, result.auth_failed) == (False, refused)


OWN_SERVER = {"smtp_host": "smtp.example.com"}


@pytest.mark.asyncio
@pytest.mark.parametrize("creds, error, refused", [
    (OWN_SERVER, smtplib.SMTPAuthenticationError(535, b"Bad credentials"), True),
    (OWN_SERVER, smtplib.SMTPAuthenticationError(454, b"Try again later"), False),
    (OWN_SERVER, smtplib.SMTPServerDisconnected("gone"), False),
    # Our own relay's login: nothing the business can reconnect
    ({}, smtplib.SMTPAuthenticationError(535, b"Bad credentials"), False),
])
async def test_email(monkeypatch, creds, error, refused):
    monkeypatch.setattr("app.channels.email.account_smtp_credentials", lambda a: creds)
    monkeypatch.setattr("app.channels.email.smtp_config", lambda a: {"username": "a@example.com"})
    monkeypatch.setattr("app.channels.email.set_sender", lambda message, cfg: None)
    monkeypatch.setattr("app.channels.email.sender_message_id", lambda cfg: "<1@example.com>")
    monkeypatch.setattr("app.channels.email.customer_address", lambda c: "c@example.com")

    def refuse(*_):
        raise error
    monkeypatch.setattr(EmailAdapter, "_smtp_send", staticmethod(refuse))
    result = await EmailAdapter().send_text(MagicMock(), _conversation(), "hi")
    assert (result.ok, result.auth_failed) == (False, refused)


SMS_KEYS = {"account_sid": "AC", "auth_token": "t", "auth_id": "MA", "api_key": "k", "api_secret": "s", "access_key": "a"}


async def _sms(monkeypatch, provider, response):
    monkeypatch.setattr(f"app.channels.sms.{provider}.get_http_client",
                        lambda: MagicMock(post=AsyncMock(return_value=response)))
    account = MagicMock(external_account_id="+15550001111",
                        encrypted_credentials=encrypt_api_key(json.dumps(SMS_KEYS)))
    return await get_provider(provider).send(account, "+447000000000", "hi")


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["twilio", "plivo", "brevo", "messagebird"])
@pytest.mark.parametrize("response, refused", [
    (httpx.Response(401, json={}), True),
    (httpx.Response(401, text="Could not verify your access level"), True),  # Plivo's is plain text
    (httpx.Response(400, json={}), False),
])
async def test_sms_by_status(monkeypatch, provider, response, refused):
    result = await _sms(monkeypatch, provider, response)
    assert (result.ok, result.auth_failed) == (False, refused)
    assert result.error == f"HTTP {response.status_code}"


@pytest.mark.asyncio
@pytest.mark.parametrize("status, refused", [("4", True), ("1", False)])
async def test_vonage(monkeypatch, status, refused):
    result = await _sms(monkeypatch, "vonage", httpx.Response(200, json={"messages": [{"status": status}]}))
    assert (result.ok, result.auth_failed) == (False, refused)


@pytest.mark.asyncio
@pytest.mark.parametrize("code, refused", [("InvalidClientTokenId", True), ("Throttling", False)])
async def test_sns(monkeypatch, code, refused):
    class Refused(Exception):
        response = {"Error": {"Code": code}}

    provider = get_provider("sns")

    def publish(*_):
        raise Refused()
    monkeypatch.setattr(type(provider), "_publish", staticmethod(publish))
    result = await provider.send(MagicMock(encrypted_credentials=encrypt_api_key("{}")), "+44", "hi")
    assert (result.ok, result.auth_failed) == (False, refused)
