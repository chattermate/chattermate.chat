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

The server's logs must not hold chat text, visitors' tokens or contact details.
"""

import logging

import pytest
from engineio import packet
from engineio.async_socket import AsyncSocket
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.agents.chat_agent import _build_chat_response_from_capture
from app.core import application  # noqa: F401 - installs the request log filter
from app.core import socketio as socketio_module
from app.core.config import settings
from app.core.socketio import _socket_logger, sio
from app.database import engine
from app.utils.response_parser import parse_response_content

CHAT_TEXT = "my order is late, call me on 0123"


@pytest.fixture
def logged(monkeypatch):
    """Everything written to any logger, whichever handlers it has."""
    lines = []
    handle = logging.Logger.handle

    def record_line(self, record):
        lines.append(record.getMessage())
        handle(self, record)

    monkeypatch.setattr(logging.Logger, "handle", record_line)
    return lines


class TestSocketPackets:
    @pytest.mark.asyncio
    async def test_packets_are_not_logged(self, logged):
        socket = AsyncSocket(sio.eio, "sid")
        socket.connected = True
        await socket.send(packet.Packet(packet.MESSAGE, data=CHAT_TEXT))

        assert not [line for line in logged if CHAT_TEXT in line]

    def test_errors_are_still_logged(self, logged):
        sio.logger.error("the socket server failed")
        sio.eio.logger.error("the transport failed")

        assert logged == ["the socket server failed", "the transport failed"]

    def test_a_debug_log_level_does_not_bring_packets_back(self, monkeypatch):
        monkeypatch.setenv("LOG_LEVEL", "debug")

        assert _socket_logger("socketio.debug-level-test").level == logging.WARNING

    def test_a_stricter_log_level_is_kept(self, monkeypatch):
        monkeypatch.setenv("LOG_LEVEL", "error")

        assert _socket_logger("socketio.error-level-test").level == logging.ERROR


def test_redis_password_is_not_logged(logged, monkeypatch):
    monkeypatch.setattr(settings, "REDIS_ENABLED", True)
    monkeypatch.setattr(settings, "REDIS_URL", "redis://:hunter2@x.cache.amazonaws.com:6379/0")
    monkeypatch.setattr(socketio_module.socketio, "AsyncRedisManager", lambda *a, **k: None)
    monkeypatch.setattr(sio, "manager", sio.manager)
    socketio_module.configure_socketio()

    assert logged
    assert not [line for line in logged if "hunter2" in line]


def test_database_errors_leave_out_the_values():
    with pytest.raises(SQLAlchemyError) as raised:
        with engine.connect() as connection:
            connection.execute(text("select * from no_such_table where note = :note"), {"note": CHAT_TEXT})

    assert CHAT_TEXT not in str(raised.value)


def test_a_rejected_ai_reply_is_not_logged(logged):
    _build_chat_response_from_capture({"message": [CHAT_TEXT], "transfer_reason": CHAT_TEXT})
    parse_response_content(f'{{"message": {{"nested": "{CHAT_TEXT}"}}}}')

    assert logged
    assert not [line for line in logged if CHAT_TEXT in line]


class TestRequestLines:
    @pytest.mark.parametrize("address, written", [
        ("/webhooks/email/1?token=s3cret", "/webhooks/email/1?token=[hidden]"),
        ("/people?stage=lead&search=ana@example.com&page=", "/people?stage=[hidden]&search=[hidden]&page="),
        ("/health", "/health"),
    ])
    def test_an_address_keeps_its_names_only(self, address, written, caplog):
        with caplog.at_level(logging.INFO, logger="uvicorn.access"):
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", address, "1.1", 200)

        assert caplog.messages == [f'127.0.0.1:5000 - "GET {written} HTTP/1.1" 200']

    def test_a_websocket_address_too(self, caplog):
        with caplog.at_level(logging.INFO, logger="uvicorn.error"):
            logging.getLogger("uvicorn.error").info('%s - "WebSocket %s" [accepted]', "127.0.0.1:5000", "/ws?token=s3cret")

        assert caplog.messages == ['127.0.0.1:5000 - "WebSocket /ws?token=[hidden]" [accepted]']
