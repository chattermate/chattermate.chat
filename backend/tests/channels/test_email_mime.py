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

Raw email as a hosted address receives it, to a channel message.
"""

from email.message import EmailMessage

from app.channels.email import CHECK_HEADER
from app.channels.email_mime import MAX_TEXT_CHARS, parse_mime


def raw(sender="Ada <Ada@Example.com>", subject="Order 12", body="Where is my order?",
        html=None, headers=None, attachment=None, charset="utf-8") -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "shop-abc@in.example.chat"
    message["Subject"] = subject
    message["Message-ID"] = "<m1@example.com>"
    for key, value in (headers or {}).items():
        message[key] = value
    if body is not None:
        message.set_content(body, charset=charset)
    if html is not None:
        if body is None:
            message.set_content(html, subtype="html")
        else:
            message.add_alternative(html, subtype="html")
    if attachment:
        message.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename=attachment)
    return message.as_bytes()


def test_plain_message():
    parsed = parse_mime(raw())
    inbound = parsed.inbound
    assert inbound.external_user_id == "ada@example.com"
    assert inbound.text == "Where is my order?"
    assert inbound.profile["subject"] == "Order 12"
    assert inbound.profile["inbound_message_id"] == "<m1@example.com>"
    assert inbound.profile["name"] == "Ada"
    assert parsed.auto_generated is False


def test_html_only_body_becomes_text():
    parsed = parse_mime(raw(body=None, html="<html><head><style>p{}</style></head>"
                                           "<body><p>Hello <b>there</b></p><script>x()</script></body></html>"))
    assert "Hello" in parsed.inbound.text and "there" in parsed.inbound.text
    assert "x()" not in parsed.inbound.text and "p{}" not in parsed.inbound.text


def test_plain_preferred_over_html():
    parsed = parse_mime(raw(body="plain words", html="<p>html words</p>"))
    assert parsed.inbound.text == "plain words"


def test_quoted_history_is_cut():
    body = "Thanks!\n\nOn Mon, 1 Dec 2026 at 10:00, Shop <s@shop.com> wrote:\n> old text"
    assert parse_mime(raw(body=body)).inbound.text == "Thanks!"


def test_chinese_subject_and_body():
    parsed = parse_mime(raw(subject="订单查询", body="我的订单在哪里？", charset="gb18030"))
    assert parsed.inbound.profile["subject"] == "订单查询"
    assert parsed.inbound.text == "我的订单在哪里？"


def test_attachments_are_named_not_kept():
    parsed = parse_mime(raw(attachment="invoice.pdf"))
    assert "invoice.pdf" in parsed.inbound.text
    assert parsed.inbound.text.startswith("Where is my order?")


def test_attachment_only_mail_still_arrives():
    message = EmailMessage()
    message["From"] = "ada@example.com"
    message["Subject"] = "photo"
    message.add_attachment(b"\x89PNG", maintype="image", subtype="png", filename="photo.png")
    assert "photo.png" in parse_mime(message.as_bytes()).inbound.text


def test_autoresponder_is_flagged():
    assert parse_mime(raw(headers={"Auto-Submitted": "auto-replied"})).auto_generated is True


def test_threading_and_check_headers_kept():
    parsed = parse_mime(raw(headers={"In-Reply-To": "<a@x>", "References": "<r@x> <a@x>",
                                     CHECK_HEADER: "cm-check-token"}))
    assert parsed.inbound.profile["in_reply_to"] == "<a@x>"
    assert parsed.inbound.profile["references"] == "<r@x> <a@x>"
    assert parsed.inbound.profile["check_token"] == "cm-check-token"


def test_long_body_is_cut():
    assert len(parse_mime(raw(body="a" * (MAX_TEXT_CHARS + 500))).inbound.text) == MAX_TEXT_CHARS


def test_no_sender_or_no_text_is_none():
    assert parse_mime(raw(sender="")) is None
    assert parse_mime(raw(body="   ")) is None


def test_garbage_is_none_or_harmless():
    assert parse_mime(b"\x00\x01 not an email") is None
