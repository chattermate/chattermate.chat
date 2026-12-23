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

Files uploaded ahead of their message: who may send or remove one, and what
happens to one nobody sends.
"""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.models.schemas.chat import MAX_FILES_PER_MESSAGE
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.services import held_uploads, message_files
from app.services.file_upload_service import MAX_FILE_SIZE, FileUploadService
from app.services.held_uploads import (
    HELD_FOR, MAX_HELD, Uploader, UploadRefused, drop_held_upload, hold_upload,
)
from app.services.message_files import attach_files, collect_files, discard_files

CONTENT = b"%PDF-1.7" + b"\x00" * 32
PDF = {"application/pdf"}


def upload(content=CONTENT, filename="guide.pdf", content_type="application/pdf") -> UploadFile:
    return UploadFile(BytesIO(content), filename=filename, headers=Headers({"content-type": content_type}))


@pytest.fixture(autouse=True)
def storage(monkeypatch):
    """Where files would be written; what was deleted from it is recorded."""
    counter = iter(range(1, 100))

    async def store(file_content, folder, filename, content_type):
        return f"/uploads/{folder}/{next(counter)}"

    deleted = AsyncMock()
    monkeypatch.setattr("app.services.file_upload_service.settings", MagicMock(S3_FILE_STORAGE=True))
    monkeypatch.setattr("app.services.file_upload_service.upload_file_to_s3", store)
    monkeypatch.setattr(held_uploads, "delete_upload", deleted)
    monkeypatch.setattr(message_files, "delete_upload", deleted)
    return deleted


@pytest.fixture
def visitor(test_customer) -> Uploader:
    return Uploader(test_customer.organization_id, customer_id=test_customer.id)


@pytest.fixture
def message(db, test_customer, test_agent) -> ChatHistory:
    session = SessionToAgent(session_id=uuid4(), customer_id=test_customer.id, agent_id=test_agent.id,
                             organization_id=test_customer.organization_id, status=SessionStatus.OPEN)
    db.add(session)
    db.flush()
    row = ChatHistory(session_id=session.session_id, customer_id=test_customer.id, agent_id=test_agent.id,
                      organization_id=test_customer.organization_id, message="Look", message_type="user")
    db.add(row)
    db.commit()
    return row


@pytest.mark.asyncio
async def test_a_held_file_belongs_to_no_message_until_it_is_sent(db, visitor, message):
    held = await hold_upload(db, visitor, upload(content_type="application/pdf; charset=binary"), PDF)
    assert (held.chat_history_id, held.content_type, held.file_size) == (None, "application/pdf", len(CONTENT))

    files = await collect_files(db, visitor, [{"upload_id": held.id}], PDF)
    attach_files(db, message, files, visitor)
    db.commit()

    db.refresh(held)
    assert held.chat_history_id == message.id
    assert db.query(FileAttachment).count() == 1


@pytest.mark.asyncio
async def test_a_file_is_sent_once(db, visitor, message):
    held = await hold_upload(db, visitor, upload(), PDF)
    attach_files(db, message, await collect_files(db, visitor, [{"upload_id": held.id}], PDF), visitor)
    db.commit()

    with pytest.raises(UploadRefused):
        await collect_files(db, visitor, [{"upload_id": held.id}], PDF)


@pytest.mark.asyncio
async def test_nobody_else_can_send_or_remove_it(db, visitor, test_user, storage):
    held = await hold_upload(db, visitor, upload(), PDF)
    others = [
        Uploader(visitor.organization_id, user_id=test_user.id),
        Uploader(visitor.organization_id, customer_id=uuid4()),
        Uploader(uuid4(), customer_id=visitor.customer_id),
        Uploader(visitor.organization_id),
    ]
    for other in others:
        with pytest.raises(UploadRefused):
            await collect_files(db, other, [{"upload_id": held.id}], PDF)
        await drop_held_upload(db, other, held.id)
    assert db.query(FileAttachment).count() == 1
    storage.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("upload_id", ["1", True, 1.5, [1], {"id": 1}, 999999])
async def test_an_id_that_names_no_upload_is_refused(db, visitor, upload_id):
    with pytest.raises(UploadRefused):
        await collect_files(db, visitor, [{"upload_id": upload_id}], PDF)


@pytest.mark.asyncio
async def test_a_type_the_agent_stopped_taking_is_refused_at_send(db, visitor):
    held = await hold_upload(db, visitor, upload(), PDF)
    with pytest.raises(ValueError):
        await collect_files(db, visitor, [{"upload_id": held.id}], {"image/png"})


@pytest.mark.asyncio
@pytest.mark.parametrize("file", [
    upload(b"<html><script>alert(1)</script></html>"),
    upload(filename="guide.html"),
    upload(filename=""),
    upload(content_type="text/html"),
    upload(b""),
])
async def test_what_is_not_its_type_is_never_held(db, visitor, file):
    with pytest.raises(UploadRefused):
        await hold_upload(db, visitor, file, PDF)
    assert db.query(FileAttachment).count() == 0


@pytest.mark.asyncio
async def test_no_more_than_the_limit_is_read_of_a_large_file(db, visitor):
    class Endless(BytesIO):
        asked = []

        def read(self, size=-1):
            self.asked.append(size)
            return CONTENT + b"\x00" * (size - len(CONTENT))

    body = Endless()
    with pytest.raises(UploadRefused, match="File size exceeds"):
        await hold_upload(db, visitor, UploadFile(body, filename="guide.pdf",
                                                  headers=Headers({"content-type": "application/pdf"})), PDF)
    assert body.asked == [MAX_FILE_SIZE + 1]


@pytest.mark.asyncio
async def test_a_new_upload_takes_the_place_of_the_persons_oldest(db, visitor, test_user, message, storage):
    """Files left behind by closed tabs never stop somebody sending another."""
    teammate = await hold_upload(db, Uploader(visitor.organization_id, user_id=test_user.id), upload(), PDF)
    sent = await hold_upload(db, visitor, upload(), PDF)
    sent.chat_history_id = message.id
    db.commit()
    left_behind = [(held.id, held.file_url) for held in
                   [await hold_upload(db, visitor, upload(), PDF) for _ in range(MAX_HELD)]]
    storage.assert_not_awaited()

    new = await hold_upload(db, visitor, upload(), PDF)

    storage.assert_awaited_once_with(left_behind[0][1])
    assert {row.id for row in db.query(FileAttachment)} == {
        teammate.id, sent.id, new.id, *(id_ for id_, _ in left_behind[1:])}


@pytest.mark.asyncio
async def test_a_refused_file_costs_nobody_theirs(db, visitor):
    for _ in range(MAX_HELD):
        await hold_upload(db, visitor, upload(), PDF)
    with pytest.raises(UploadRefused):
        await hold_upload(db, visitor, upload(b"<html>"), PDF)
    assert db.query(FileAttachment).count() == MAX_HELD


@pytest.mark.asyncio
async def test_no_database_connection_is_held_while_the_file_is_stored(db, visitor, monkeypatch):
    async def store(**_):
        assert not db.in_transaction()
        return "/uploads/x"
    monkeypatch.setattr("app.services.file_upload_service.upload_file_to_s3", store)
    db.query(FileAttachment).count()  # as the request's own checks do
    assert (await hold_upload(db, visitor, upload(), PDF)).file_url == "/uploads/x"


@pytest.mark.asyncio
async def test_an_unsent_file_is_cleared_after_its_time_and_a_sent_one_kept(db, visitor, message, storage):
    unsent = await hold_upload(db, visitor, upload(), PDF)
    sent = await hold_upload(db, visitor, upload(), PDF)
    sent.chat_history_id = message.id
    for row in (unsent, sent):
        row.created_at = datetime.now(timezone.utc) - HELD_FOR - timedelta(minutes=1)
    db.commit()
    unsent_url, sent_id = unsent.file_url, sent.id

    fresh = await hold_upload(db, visitor, upload(), PDF)

    assert {row.id for row in db.query(FileAttachment)} == {sent_id, fresh.id}
    storage.assert_awaited_once_with(unsent_url)


@pytest.mark.asyncio
async def test_a_message_takes_only_so_many_files(db, visitor, storage):
    inline = {"content": "aGk=", "filename": "notes.txt", "content_type": "text/plain"}
    with pytest.raises(ValueError, match="files at a time"):
        await collect_files(db, visitor, [inline] * (MAX_FILES_PER_MESSAGE + 1), {"text/plain"})


@pytest.mark.asyncio
async def test_a_removed_file_is_deleted_and_removing_it_again_does_nothing(db, visitor, storage):
    held = await hold_upload(db, visitor, upload(), PDF)
    url, held_id = held.file_url, held.id
    await drop_held_upload(db, visitor, held_id)
    await drop_held_upload(db, visitor, held_id)
    assert db.query(FileAttachment).count() == 0
    storage.assert_awaited_once_with(url)


@pytest.mark.asyncio
async def test_a_file_refused_after_others_leaves_only_the_held_ones(db, visitor, storage):
    """So the same message, without the bad file, can be sent again."""
    held = await hold_upload(db, visitor, upload(), PDF)
    inline = {"content": "aGk=", "filename": "notes.txt", "content_type": "text/plain"}
    with pytest.raises(ValueError):
        await collect_files(db, visitor, [{"upload_id": held.id}, inline, {"upload_id": 999999}],
                            PDF | {"text/plain"})
    storage.assert_awaited_once()
    assert storage.await_args.args[0] != held.file_url
    assert db.query(FileAttachment).count() == 1


@pytest.mark.asyncio
async def test_a_stored_file_whose_row_fails_is_deleted(db, visitor, storage, monkeypatch):
    monkeypatch.setattr(held_uploads.FileAttachmentRepository, "create_attachment",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    with pytest.raises(RuntimeError):
        await hold_upload(db, visitor, upload(), PDF)
    storage.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_storage_failure_tells_the_sender_nothing_about_storage(db, visitor, monkeypatch):
    monkeypatch.setattr("app.services.file_upload_service.upload_file_to_s3",
                        AsyncMock(side_effect=RuntimeError("AccessDenied on arn:aws:s3:::bucket")))
    with pytest.raises(UploadRefused) as refused:
        await hold_upload(db, visitor, upload(), PDF)
    assert "arn" not in str(refused.value)
    assert db.query(FileAttachment).count() == 0
