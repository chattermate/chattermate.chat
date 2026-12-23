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

A reply's files on a messaging channel: shown there where it can, a link otherwise.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.channels import get_adapter
from app.channels.base import OutboundMedia, SendResult, WindowStatus
from app.channels.constants import MessageSource
from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.repositories.channels import ChannelAccountRepository, ChannelConversationRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services import channel_files, message_delivery
from app.services.message_delivery import deliver_to_customer

OK = SendResult(ok=True, external_message_id="m1")
REFUSED = SendResult(ok=False, error="wrong codec")
MB = 1024 * 1024


@pytest.fixture(autouse=True)
def socket(monkeypatch):
    sio = MagicMock()
    sio.emit = AsyncMock()
    monkeypatch.setattr(message_delivery, "sio", sio)


@pytest.fixture
def adapter(monkeypatch):
    adapter = MagicMock(channel_type="telegram", max_text_length=4096, media_limits={"video/mp4": 20 * MB})
    adapter.check_delivery_window.return_value = WindowStatus.OK
    adapter.format_outbound.side_effect = lambda text: text
    adapter.send_text = AsyncMock(return_value=OK)
    adapter.send_media = AsyncMock(return_value=OK)
    monkeypatch.setattr(message_delivery, "get_adapter", lambda channel: adapter)
    return adapter


@pytest.fixture
def send(db, test_agent, test_customer, test_organization):
    """Deliver a reply carrying these (content type, bytes) files."""
    session = SessionToAgentRepository(db).create_session(
        session_id=uuid4(), agent_id=test_agent.id, customer_id=test_customer.id,
        organization_id=test_organization.id, channel="telegram")
    account = ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="telegram", external_account_id="bot1",
        credentials={"bot_token": "1:a"}, display_name="@bot")
    ChannelConversationRepository(db).create(
        channel_account_id=account.id, channel_type="telegram", external_conversation_id="222",
        external_user_id="111", session_id=session.session_id, organization_id=test_organization.id,
        agent_id=test_agent.id, customer_id=test_customer.id)

    async def deliver(text, *files):
        message = ChatHistory(session_id=session.session_id, customer_id=test_customer.id, agent_id=test_agent.id,
                              organization_id=test_organization.id, message=text, message_type="agent")
        db.add(message)
        db.flush()
        for index, (content_type, size) in enumerate(files):
            db.add(FileAttachment(
                file_url=f"/api/v1/uploads/chat_attachments/o/{index}", filename=f"file{index}",
                content_type=content_type, file_size=size, chat_history_id=message.id,
                organization_id=test_organization.id))
        db.commit()
        payload = {"message": text, "attachments": [{}] * len(files)}
        return await deliver_to_customer(db, session, payload, message_id=message.id, source=MessageSource.HUMAN)
    return deliver


def texts(adapter):
    return [call.args[2] for call in adapter.send_text.await_args_list]


@pytest.mark.asyncio
async def test_a_file_the_channel_shows_is_sent_after_the_text(adapter, send):
    assert (await send("Here you go", ("video/mp4", MB))).ok
    assert texts(adapter) == ["Here you go"]
    media = adapter.send_media.await_args.args[2]
    # The platform fetches it from outside, so the address must be complete
    assert media.url.startswith("http") and "sig=" in media.url


@pytest.mark.asyncio
async def test_other_files_go_as_links_under_the_text(adapter, send):
    assert (await send("Here you go", ("text/csv", 10), ("video/mp4", 21 * MB))).ok
    adapter.send_media.assert_not_awaited()
    [text] = texts(adapter)
    assert text.startswith("Here you go\n\nfile0: http")
    assert "\nfile1: http" in text
    assert "/files/shared/" in text


@pytest.mark.asyncio
async def test_a_reply_of_files_only_is_delivered(adapter, send):
    """It used to be dropped and reported as sent."""
    assert (await send("", ("video/mp4", MB))).ok
    adapter.send_media.assert_awaited_once()
    adapter.send_text.assert_not_awaited()

    assert (await send("", ("text/csv", 10))).ok
    assert texts(adapter)[0].startswith("file0: http")


@pytest.mark.asyncio
async def test_a_file_the_platform_turns_down_goes_as_a_link(adapter, send):
    adapter.send_media.return_value = REFUSED
    assert (await send("Here you go", ("video/mp4", MB))).ok
    assert texts(adapter)[0] == "Here you go"
    assert texts(adapter)[1].startswith("file0: http")


@pytest.mark.asyncio
async def test_links_that_do_not_fit_get_their_own_message(adapter, send):
    adapter.max_text_length = 200
    assert (await send("x" * 190, ("text/csv", 10))).ok
    assert [text[:4] for text in texts(adapter)] == ["xxxx", "file"]


@pytest.mark.asyncio
async def test_links_too_long_together_go_one_by_one(adapter, send):
    adapter.max_text_length = 200
    assert (await send("Here", ("text/csv", 10), ("text/csv", 10))).ok
    assert [text[:5] for text in texts(adapter)] == ["Here", "file0", "file1"]


@pytest.mark.asyncio
async def test_a_channels_formatting_leaves_the_links_alone(adapter, send, monkeypatch):
    """A text message drops Markdown's marks, and "__" is common in file names."""
    link = "https://shop.example.com/img__large.png"
    monkeypatch.setattr(channel_files, "shared_file_link", lambda id_: link)
    adapter.format_outbound.side_effect = get_adapter("sms").format_outbound
    await send("**Here** you go", ("text/csv", 10))
    await send("", ("text/csv", 10))
    adapter.send_media.return_value = REFUSED
    await send("", ("video/mp4", MB))
    assert texts(adapter) == [f"Here you go\n\nfile0: {link}", f"file0: {link}", f"file0: {link}"]


@pytest.mark.asyncio
async def test_each_file_is_remembered_by_its_own_platform_id(adapter, send, monkeypatch):
    text, file = AsyncMock(), AsyncMock()
    monkeypatch.setattr(message_delivery, "record_sent", text)
    monkeypatch.setattr(message_delivery, "record_file_sent", file)
    adapter.send_media.side_effect = [SendResult(ok=True, external_message_id=f"file{i}") for i in range(4)]

    await send("Here you go", ("video/mp4", MB), ("video/mp4", MB))
    assert text.await_args.args[3] == "m1"
    assert [call.args[3] for call in file.await_args_list] == ["file0", "file1"]

    # Without a text the first file is the message
    file.reset_mock()
    await send("", ("video/mp4", MB), ("video/mp4", MB))
    assert text.await_args.args[3] == "file2"
    assert [call.args[3] for call in file.await_args_list] == ["file3"]


@pytest.mark.asyncio
async def test_a_file_that_never_arrives_is_reported(adapter, send):
    adapter.send_media.return_value = REFUSED
    adapter.send_text.side_effect = [OK, SendResult(ok=False, error="blocked")]
    result = await send("Here you go", ("video/mp4", MB))
    assert (result.ok, result.reason) == (False, "blocked")


@pytest.mark.asyncio
async def test_files_are_not_sent_after_a_text_that_failed(adapter, send):
    adapter.send_text.return_value = SendResult(ok=False, error="blocked")
    assert not (await send("Here you go", ("video/mp4", MB))).ok
    adapter.send_media.assert_not_awaited()


# ---- What each platform is sent ----

def _media(content_type):
    return OutboundMedia(url="https://files.example/x", content_type=content_type, filename="x")


CONVERSATION = MagicMock(external_conversation_id="222")


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type, method, field", [
    ("image/png", "sendPhoto", "photo"), ("image/gif", "sendAnimation", "animation"),
    ("video/mp4", "sendVideo", "video"), ("application/pdf", "sendDocument", "document"),
])
async def test_telegram_sends_each_kind_its_own_way(monkeypatch, content_type, method, field):
    call = AsyncMock(return_value={"ok": True, "result": {"message_id": 5}})
    monkeypatch.setattr("app.channels.telegram._call_api", call)
    adapter = get_adapter("telegram")
    monkeypatch.setattr(adapter, "_bot_token", lambda account: "1:a")
    assert (await adapter.send_media(MagicMock(), CONVERSATION, _media(content_type))).ok
    assert call.await_args.args[1:] == (method, {"chat_id": "222", field: "https://files.example/x"})


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type, expected", [
    ("image/png", {"type": "image", "image": {"link": "https://files.example/x"}}),
    ("video/mp4", {"type": "video", "video": {"link": "https://files.example/x"}}),
    ("application/pdf", {"type": "document", "document": {"link": "https://files.example/x", "filename": "x"}}),
])
async def test_whatsapp_sends_each_kind_its_own_way(monkeypatch, content_type, expected):
    post = AsyncMock(return_value=OK)
    monkeypatch.setattr("app.channels.whatsapp.graph_post", post)
    adapter = get_adapter("whatsapp")
    monkeypatch.setattr(adapter, "access_token", lambda account: "t")
    await adapter.send_media(MagicMock(external_account_id="PN"), CONVERSATION, _media(content_type))
    assert expected.items() <= post.await_args.args[2].items()


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["messenger", "instagram"])
@pytest.mark.parametrize("content_type, kind", [
    ("image/png", "image"), ("video/mp4", "video"), ("application/pdf", "file")])
async def test_messenger_and_instagram_send_an_attachment(monkeypatch, channel, content_type, kind):
    post = AsyncMock(return_value=OK)
    monkeypatch.setattr("app.channels.messenger.graph_post", post)
    adapter = get_adapter(channel)
    monkeypatch.setattr(adapter, "access_token", lambda account: "t")
    await adapter.send_media(MagicMock(settings={}), CONVERSATION, _media(content_type))
    assert post.await_args.args[2]["message"] == {
        "attachment": {"type": kind, "payload": {"url": "https://files.example/x"}}}


@pytest.mark.parametrize("channel", ["slack", "line", "sms", "email"])
def test_the_other_channels_send_links(channel):
    assert not get_adapter(channel).media_limits
