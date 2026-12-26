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

"""Files that go out with a ticket's answer: on the email, and in the chat."""

from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import settings
from app.models.file_attachment import FileAttachment
from app.services import ticket_files
from app.services.ticket_files import LoadedFile, TicketFile

SHOT = TicketFile("tickets/shot.png", "shot.png", "image/png")


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_read_does_not_stop_the_others():
    read = AsyncMock(side_effect=[OSError("gone"), b"x"])
    with patch.object(ticket_files, "load_upload", read):
        loaded = await ticket_files.load_files([TicketFile("a", "a.png", "image/png"), SHOT])
    assert [file.file for file in loaded] == [SHOT]


def test_the_email_gets_real_attachments():
    message = EmailMessage()
    message.set_content("Hello")
    ticket_files.attach_to_email(message, [LoadedFile(SHOT, b"png")])
    [part] = message.iter_attachments()
    assert (part.get_filename(), part.get_content_type(), part.get_content()) == ("shot.png", "image/png", b"png")


@pytest.mark.asyncio
async def test_the_chat_gets_its_own_copy(db, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "S3_FILE_STORAGE", False)
    organization_id = uuid4()
    [sent] = await ticket_files.attach_to_chat(
        db, SimpleNamespace(id=7, organization_id=organization_id), [LoadedFile(SHOT, b"png")])
    db.commit()
    row = db.query(FileAttachment).one()
    assert (row.chat_history_id, row.filename, row.file_size) == (7, "shot.png", 3)
    assert row.file_url != SHOT.file_url and str(organization_id) in row.file_url
    assert set(sent) == {"filename", "file_url", "content_type", "file_size"}


@pytest.mark.asyncio
async def test_a_copy_that_fails_leaves_no_row(db):
    with patch.object(ticket_files, "store_upload", AsyncMock(side_effect=OSError("full"))):
        assert await ticket_files.attach_to_chat(
            db, SimpleNamespace(id=7, organization_id=uuid4()), [LoadedFile(SHOT, b"png")]) == []
    assert db.query(FileAttachment).count() == 0
