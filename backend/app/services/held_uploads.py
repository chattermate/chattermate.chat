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

Files uploaded ahead of the message (or other record) they belong to.

A large file does not fit inside a chat message, so it is uploaded on its
own first: the file is checked and stored, and kept as an attachment that
belongs to nothing yet ("held"). Sending names it by id, and only the person
who uploaded it can (message_files.attach_files gives it to the message). What is
never sent is deleted after HELD_FOR, when the same organization next uploads.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Set
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database import release_connection
from app.models.file_attachment import FileAttachment
from app.repositories.file_attachment import FileAttachmentRepository
from app.services.file_storage import delete_upload
from app.services.file_upload_service import FileUploadService

logger = get_logger(__name__)

HELD_FOR = timedelta(hours=24)
# Per person, the oldest making room: enough for one message and a change of mind
MAX_HELD = 6
MAX_FILENAME_LENGTH = 255

NO_LONGER_HELD = "This file is no longer available. Attach it again."


class UploadRefused(ValueError):
    """The file can't be taken; the message says why, to the person sending it."""


@dataclass(frozen=True)
class Uploader:
    """Who a held file belongs to: a teammate or a visitor."""
    organization_id: UUID | str
    user_id: Optional[UUID | str] = None
    customer_id: Optional[UUID | str] = None


async def _read(file: UploadFile, content_type: str) -> bytes:
    """The file's bytes, reading no further than one past its type's limit
    (check_content refuses it there)."""
    return await file.read(FileUploadService.size_limit(content_type) + 1)


async def _clear_unsent(db: Session, uploader: Uploader) -> None:
    """Delete what nobody will send: the person's oldest files beyond MAX_HELD
    (a closed tab leaves its own behind), and the organization's old ones.
    Best effort: a failed clean-up never fails somebody's upload."""
    repo = FileAttachmentRepository(db)
    try:
        unsent = repo.take_held_beyond(
            MAX_HELD, uploader.organization_id, uploader.user_id, uploader.customer_id)
        unsent += repo.take_stale_held(uploader.organization_id, datetime.now(timezone.utc) - HELD_FOR)
    except Exception as e:
        db.rollback()
        logger.error(f"Could not clear old uploads of organization {uploader.organization_id}: {e}")
        return
    for file_url in unsent:
        await delete_upload(file_url)


async def hold_upload(db: Session, uploader: Uploader, file: UploadFile,
                      allowed_types: Optional[Set[str]] = None) -> FileAttachment:
    """Check and store a file for a message still to be sent."""
    filename = (file.filename or '')[-MAX_FILENAME_LENGTH:]
    # Without parameters: a recorder adds its codecs to the type
    content_type = (file.content_type or '').split(';')[0].strip().lower()
    release_connection(db)  # not held while the file goes to storage
    try:
        FileUploadService.check_type(filename, content_type, allowed_types)
        stored = await FileUploadService.store_file(
            await _read(file, content_type), filename, content_type,
            str(uploader.organization_id), allowed_types)
    except ValueError as refused:
        raise UploadRefused(str(refused))
    try:
        held = FileAttachmentRepository(db).create_attachment(
            file_url=stored['file_url'],
            filename=stored['filename'],
            content_type=stored['content_type'],
            file_size=stored['size'],
            organization_id=uploader.organization_id,
            uploaded_by_user_id=uploader.user_id,
            uploaded_by_customer_id=uploader.customer_id,
        )
    except Exception:
        db.rollback()
        await delete_upload(stored['file_url'])
        raise
    await _clear_unsent(db, uploader)
    return held


def held_uploads(db: Session, uploader: Uploader, ids: Iterable[int]) -> List[FileAttachment]:
    """The uploader's held files, in the order asked for."""
    wanted = list(ids)
    found = {held.id: held for held in FileAttachmentRepository(db).get_held(
        wanted, uploader.organization_id, uploader.user_id, uploader.customer_id)}
    if len(found) < len(wanted):
        raise UploadRefused(NO_LONGER_HELD)
    return [found[id_] for id_ in wanted]


async def drop_held_upload(db: Session, uploader: Uploader, upload_id: int) -> None:
    """Delete a held file its uploader took back. Nothing to do once it is
    sent or gone."""
    file_url = FileAttachmentRepository(db).take_held(
        upload_id, uploader.organization_id, uploader.user_id, uploader.customer_id)
    if file_url:
        await delete_upload(file_url)
