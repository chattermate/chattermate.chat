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

The files on a chat message, whoever sends it.

A message brings each file either inside it, as base64, or by the id of one
uploaded beforehand (held_uploads). Both become the same stored attachment.
"""

from dataclasses import dataclass
from typing import List, Optional, Set

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.models.schemas.chat import MAX_FILES_PER_MESSAGE
from app.repositories.file_attachment import FileAttachmentRepository
from app.services.file_storage import delete_upload, public_url
from app.services.file_upload_service import FileUploadService
from app.services.held_uploads import NO_LONGER_HELD, Uploader, UploadRefused, held_uploads

logger = get_logger(__name__)

# How a message names a file uploaded beforehand
UPLOAD_ID = 'upload_id'
TOO_MANY_FILES = f"Send up to {MAX_FILES_PER_MESSAGE} files at a time."


@dataclass(frozen=True)
class MessageFile:
    """A stored file, ready to go on a message."""
    file_url: str
    filename: str
    content_type: str
    size: int
    # Its attachment, for one uploaded beforehand
    held_id: Optional[int] = None


def _held(db: Session, uploader: Uploader, upload_id, allowed_types: Set[str]) -> MessageFile:
    if isinstance(upload_id, bool) or not isinstance(upload_id, int):
        raise UploadRefused(NO_LONGER_HELD)
    attachment, = held_uploads(db, uploader, [upload_id])
    # The agent's file types may have changed since
    FileUploadService.check_type(attachment.filename, attachment.content_type, allowed_types)
    return MessageFile(attachment.file_url, attachment.filename, attachment.content_type,
                       attachment.file_size, held_id=attachment.id)


async def _inline(uploader: Uploader, file_data: dict, allowed_types: Set[str]) -> MessageFile:
    stored = await FileUploadService.upload_file(
        file_data=file_data, org_id=str(uploader.organization_id),
        customer_id=uploader.customer_id, user_id=uploader.user_id, allowed_types=allowed_types)
    return MessageFile(stored['file_url'], stored['filename'], stored['content_type'], stored['size'])


async def collect_files(db: Session, uploader: Uploader, files: List[dict],
                        allowed_types: Set[str]) -> List[MessageFile]:
    """Every file on the message, stored; ValueError when one isn't allowed,
    leaving none of them behind."""
    if len(files) > MAX_FILES_PER_MESSAGE:
        raise ValueError(TOO_MANY_FILES)
    collected: List[MessageFile] = []
    try:
        for file_data in files:
            if file_data.get(UPLOAD_ID) is not None:
                collected.append(_held(db, uploader, file_data[UPLOAD_ID], allowed_types))
            else:
                collected.append(await _inline(uploader, file_data, allowed_types))
    except Exception:
        await discard_files(collected)
        raise
    return collected


async def discard_files(files: List[MessageFile]) -> None:
    """Delete files whose message wasn't stored. A held one stays held, so the
    same message can be sent again."""
    for file in files:
        if file.held_id is None:
            await delete_upload(file.file_url)


def attach_files(db: Session, message: ChatHistory, files: List[MessageFile], uploader: Uploader) -> None:
    """Put the files on the message, in the caller's transaction."""
    for file in files:
        if file.held_id is not None:
            if not FileAttachmentRepository(db).claim_held(file.held_id, message.id):
                # Another message sent at the same moment has it
                logger.warning(f"Upload {file.held_id} was already sent, not on message {message.id}")
            continue
        db.add(FileAttachment(
            file_url=file.file_url,
            filename=file.filename,
            content_type=file.content_type,
            file_size=file.size,
            chat_history_id=message.id,
            organization_id=uploader.organization_id,
            uploaded_by_user_id=uploader.user_id,
            uploaded_by_customer_id=uploader.customer_id,
        ))


def client_files(files: List[MessageFile]) -> List[dict]:
    """The files as the widget and the inbox take them, each with a link that works now."""
    return [
        {
            'filename': file.filename,
            'file_url': public_url(file.file_url),
            'content_type': file.content_type,
            'file_size': file.size,
        }
        for file in files
    ]
