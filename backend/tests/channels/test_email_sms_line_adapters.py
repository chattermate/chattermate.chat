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

import pytest
from unittest.mock import MagicMock

from app.channels import get_adapter
from app.channels.email import (
    EmailAdapter, reply_references, strip_quoted_reply, thread_key, verify_webhook_token,
)
from app.channels.email_state import address_of
from app.channels.line import LineAdapter


class TestEmailAdapter:
    def test_parse_sendgrid_style(self):
        payload = {
            "from": "Ada Lovelace <ada@example.com>",
            "to": "support@acme.com",
            "subject": "Order issue",
            "text": "My order never arrived.\n\nOn Mon, Jul 7 2026 support wrote:\n> earlier reply",
            "headers": "Message-ID: <abc123@mail.example.com>\nDate: Mon, 7 Jul 2026",
        }
        m = get_adapter("email").parse_inbound(payload)[0]
        assert m.external_conversation_id == thread_key("ada@example.com", "Order issue")
        assert m.external_user_id == "ada@example.com"
        assert m.text == "My order never arrived."
        assert m.profile["subject"] == "Order issue"
        assert m.profile["inbound_message_id"] == "<abc123@mail.example.com>"

    def test_threading_headers_from_raw_headers(self):
        # Providers that forward the raw header block (dict or string) — the
        # threading headers are pulled back out for ticket-reply matching.
        string_headers = get_adapter("email").parse_inbound({
            "from": "ada@example.com", "text": "still broken",
            "headers": ("Message-ID: <r@mail>\n"
                        "In-Reply-To: <ticket-1.a@acme.com>\n"
                        "References: <ticket-1.root@acme.com> <ticket-1.a@acme.com>"),
        })[0]
        assert string_headers.profile["in_reply_to"] == "<ticket-1.a@acme.com>"
        assert string_headers.profile["references"] == (
            "<ticket-1.root@acme.com> <ticket-1.a@acme.com>")

        dict_headers = get_adapter("email").parse_inbound({
            "from": "ada@example.com", "text": "still broken",
            "headers": {"In-Reply-To": "<ticket-2.a@acme.com>", "References": "<ticket-2.root@acme.com>"},
        })[0]
        assert dict_headers.profile["in_reply_to"] == "<ticket-2.a@acme.com>"
        assert dict_headers.profile["references"] == "<ticket-2.root@acme.com>"

    def test_threading_headers_from_flattened_payload(self):
        # A provider that promotes headers to lowercased top-level fields.
        m = get_adapter("email").parse_inbound({
            "from": "ada@example.com", "text": "still broken",
            "in-reply-to": "<ticket-3.a@acme.com>",
            "references": "<ticket-3.root@acme.com> <ticket-3.a@acme.com>",
        })[0]
        assert m.profile["in_reply_to"] == "<ticket-3.a@acme.com>"
        assert m.profile["references"] == "<ticket-3.root@acme.com> <ticket-3.a@acme.com>"

    def test_threading_headers_absent_default_to_empty(self):
        m = get_adapter("email").parse_inbound({
            "from": "ada@example.com", "text": "hi", "subject": "New question",
        })[0]
        assert m.profile["in_reply_to"] == ""
        assert m.profile["references"] == ""

    def test_parse_brevo_style(self):
        payload = {
            "From": {"Address": "Ada@Example.com", "Name": "Ada"},
            "Subject": "Hi",
            "RawTextBody": "hello there",
            "MessageId": "<m1@brevo>",
        }
        m = get_adapter("email").parse_inbound(payload)[0]
        assert m.external_user_id == "ada@example.com"
        assert address_of(m.external_conversation_id) == "ada@example.com"
        assert m.external_message_id == "<m1@brevo>"

    def test_parse_no_sender_or_body_yields_nothing(self):
        assert get_adapter("email").parse_inbound({"text": "x"}) == []
        assert get_adapter("email").parse_inbound({"from": "a@b.co", "text": "  "}) == []

    def test_all_quoted_body_falls_back_to_raw(self):
        # Over-eager stripping must never drop a message entirely
        m = get_adapter("email").parse_inbound({"from": "a@b.co", "text": "> all quoted"})[0]
        assert m.text == "> all quoted"

    def test_auto_generated_mail_dropped(self):
        payload = {"from": "a@b.co", "text": "I am out of office",
                   "headers": "Auto-Submitted: auto-replied\nMessage-ID: <x@y>"}
        assert get_adapter("email").parse_inbound(payload) == []

    def test_strip_quoted_reply(self):
        text = "New content\n> old line\nOn Tue, someone wrote:\nmore old"
        assert strip_quoted_reply(text) == "New content"

    def test_smtp_config_per_inbox_and_fallback(self):
        import json
        from app.channels.email import smtp_config
        from app.models.channels import ChannelAccount
        from app.core.security import encrypt_api_key
        from app.core.config import settings

        per = ChannelAccount(external_account_id="support@acme.com",
            encrypted_credentials=encrypt_api_key(json.dumps({
                "smtp_host": "smtp.acme.com", "smtp_port": 465,
                "smtp_username": "u", "smtp_password": "p", "from_email": "help@acme.com"})))
        cfg = smtp_config(per)
        assert cfg["host"] == "smtp.acme.com" and cfg["port"] == 465
        assert cfg["use_ssl"] is True and cfg["from_email"] == "help@acme.com"

        fallback = ChannelAccount(external_account_id="x@y.com",
            encrypted_credentials=encrypt_api_key(json.dumps({})))
        cfg2 = smtp_config(fallback)
        assert cfg2["host"] == settings.SMTP_SERVER
        # Never sent as the inbox's own address, which the platform can't
        # sign: from the platform's, with replies going to the inbox
        assert cfg2["from_email"] == settings.FROM_EMAIL
        assert cfg2["reply_to"] == "x@y.com"

    def test_conversation_state(self):
        adapter = EmailAdapter()
        m = adapter.parse_inbound({"from": "a@b.co", "text": "hi", "subject": "S",
                                   "headers": "Message-ID: <x@y>"})[0]
        state = adapter.conversation_state(m)
        assert state == {"last_message_id": "<x@y>", "references": "<x@y>", "subject": "S"}

    def test_threads_are_keyed_by_sender_and_subject(self):
        same = {thread_key("a@b.co", s) for s in
                ("Order 42", "Re: Order 42", "RE: Fwd: order  42", "AW: Order 42", "Re[2]: Order 42")}
        assert len(same) == 1
        assert thread_key("a@b.co", "Order 43") not in same
        assert thread_key("c@d.co", "Order 42") not in same
        assert address_of(thread_key("a#b@c.co", "x")) == "a#b@c.co"
        assert address_of("legacy@c.co") == "legacy@c.co"

    def test_a_conversation_is_titled_with_the_bare_subject(self):
        adapter = EmailAdapter()
        m = adapter.parse_inbound({"from": "a@b.co", "text": "hi", "subject": "Re:  Where is\n my order"})[0]
        assert adapter.conversation_title(m) == "Where is my order"
        m = adapter.parse_inbound({"from": "a@b.co", "text": "hi"})[0]
        assert adapter.conversation_title(m) is None

    def test_references_carry_the_thread(self):
        assert reply_references("<r@x> <a@x>", "<b@x>") == "<r@x> <a@x> <b@x>"
        assert reply_references("<b@x>", "<b@x>") == "<b@x>"
        long = " ".join(f"<{i}@x>" for i in range(20))
        kept = reply_references(long, "<new@x>").split()
        assert len(kept) == 10 and kept[0] == "<0@x>" and kept[-1] == "<new@x>"

    @pytest.mark.asyncio
    async def test_a_reply_goes_to_the_customer_in_their_thread(self, monkeypatch):
        sent = []
        monkeypatch.setattr(EmailAdapter, "_smtp_send", staticmethod(lambda cfg, message: sent.append(message)))
        monkeypatch.setattr("app.channels.email.smtp_config", lambda account: {"from_email": "s@acme.com"})
        conversation = MagicMock(external_conversation_id=thread_key("ada@example.com", "Order"),
                                 external_user_id="ada@example.com",
                                 extra={"subject": "Order", "last_message_id": "<a2@x>",
                                        "references": "<a1@x> <a2@x>"})
        result = await EmailAdapter().send_text(MagicMock(), conversation, "On its way")
        assert result.ok
        assert sent[0]["To"] == "ada@example.com"
        assert sent[0]["Subject"] == "Re: Order"
        assert sent[0]["In-Reply-To"] == "<a2@x>" and sent[0]["References"] == "<a1@x> <a2@x>"
        # A Date, and a Message-ID on the sender's domain, not the server's host name
        assert sent[0]["Date"] and sent[0]["Message-ID"].endswith("@acme.com>")
        assert len(sent[0].get_all("Message-ID")) == 1 and len(sent[0].get_all("Date")) == 1

        legacy = MagicMock(external_conversation_id="old@example.com", external_user_id=None, extra={})
        await EmailAdapter().send_text(MagicMock(), legacy, "hi")
        assert sent[1]["To"] == "old@example.com"

    def test_webhook_token(self):
        account = MagicMock(webhook_secret="tok")
        assert verify_webhook_token(account, "tok") is True
        assert verify_webhook_token(account, "nope") is False
        assert verify_webhook_token(account, "") is False


class TestLineAdapter:
    PAYLOAD = {
        "destination": "Ubot1",
        "events": [{
            "type": "message",
            "timestamp": 1720000000000,
            "source": {"type": "user", "userId": "Ucust9"},
            "message": {"type": "text", "id": "m100", "text": "konnichiwa"},
        }, {
            "type": "follow",
            "source": {"type": "user", "userId": "Ucust9"},
        }],
    }

    def test_parse_inbound(self):
        messages = get_adapter("line").parse_inbound(self.PAYLOAD)
        assert len(messages) == 1
        m = messages[0]
        assert m.external_account_id == "Ubot1"
        assert m.external_conversation_id == "Ucust9"
        assert m.text == "konnichiwa"
        assert m.timestamp.tzinfo is not None

    @pytest.mark.asyncio
    async def test_send_typing_calls_loading_animation(self, monkeypatch):
        from unittest.mock import AsyncMock
        adapter = LineAdapter()
        account = MagicMock()
        conv = MagicMock(external_conversation_id="Ucust9")
        monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_access_token": "tok"})
        post = AsyncMock()
        monkeypatch.setattr("app.channels.line._get_http_client",
                            lambda: MagicMock(post=post))
        await adapter.send_typing(account, conv)
        assert post.await_args.args[0].endswith("/chat/loading/start")
        assert post.await_args.kwargs["json"]["chatId"] == "Ucust9"

    def _profile_client(self, monkeypatch, status, body):
        from unittest.mock import AsyncMock
        monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_access_token": "tok"})
        get = AsyncMock(return_value=MagicMock(status_code=status, json=lambda: body))
        monkeypatch.setattr("app.channels.line._get_http_client", lambda: MagicMock(get=get))
        return get

    @pytest.mark.asyncio
    async def test_fetch_profile_reads_the_display_name(self, monkeypatch):
        get = self._profile_client(monkeypatch, 200, {"userId": "Ucust9", "displayName": "Somchai"})
        assert await LineAdapter().fetch_profile(MagicMock(), "Ucust9") == {"name": "Somchai"}
        assert get.await_args.args[0].endswith("/profile/Ucust9")
        assert get.await_args.kwargs["headers"] == {"Authorization": "Bearer tok"}

    @pytest.mark.asyncio
    async def test_fetch_profile_of_a_non_friend_keeps_the_placeholder(self, monkeypatch):
        """LINE answers 404 for someone who hasn't added the account as a friend."""
        self._profile_client(monkeypatch, 404, {"message": "Not found"})
        assert await LineAdapter().fetch_profile(MagicMock(), "Ucust9") == {}

    @pytest.mark.asyncio
    async def test_fetch_profile_survives_a_network_error(self, monkeypatch, caplog):
        """A timeout (whose message is empty) keeps the placeholder and is logged by its type."""
        import httpx
        from unittest.mock import AsyncMock
        monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_access_token": "tok"})
        monkeypatch.setattr("app.channels.line._get_http_client",
                            lambda: MagicMock(get=AsyncMock(side_effect=httpx.ConnectTimeout(""))))
        with caplog.at_level("INFO", logger="app.channels.line"):
            assert await LineAdapter().fetch_profile(MagicMock(id="acct"), "Ucust9") == {}
        assert "ConnectTimeout" in caplog.text

    @pytest.mark.asyncio
    async def test_send_with_a_saved_non_ascii_token_asks_for_reconnect(self, monkeypatch):
        from unittest.mock import AsyncMock
        monkeypatch.setattr("app.channels.line.credentials",
                            lambda a: {"channel_access_token": "tok\u200b"})
        post = AsyncMock()
        monkeypatch.setattr("app.channels.line._get_http_client", lambda: MagicMock(post=post))

        result = await LineAdapter().send_text(MagicMock(), MagicMock(), "hi")

        assert (result.ok, result.auth_failed) == (False, True)
        assert "channel access token contains a character" in result.error
        post.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_verify_signature(self, monkeypatch):
        adapter = LineAdapter()
        body = json.dumps(self.PAYLOAD).encode()
        secret = "line-secret"
        signature = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
        account = MagicMock()
        monkeypatch.setattr("app.channels.line.credentials", lambda a: {"channel_secret": secret})
        assert await adapter.verify_webhook({"x-line-signature": signature}, body, account) is True
        assert await adapter.verify_webhook({"x-line-signature": "bad"}, body, account) is False
        assert await adapter.verify_webhook({}, body, None) is False
