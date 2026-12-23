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
Files that go to a customer with a ticket message: attached to the email, or
to the message in the chat. Only an extension has any
(app.services.ticket_extensions.resolution_files).
"""

from dataclasses import dataclass
from email.message import EmailMessage
from typing import List, Optional
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.services.file_storage import delete_upload, load_upload, resolve_public_url, store_upload

logger = get_logger(__name__)

# Mail servers refuse larger messages, and base64 adds a third
MAX_EMAIL_FILES_BYTES = 10 * 1024 * 1024
LEFT_OUT_OF_EMAIL = "Some files were too large to attach. Reply to this email if you need them."
CHAT_FOLDER = "chat_attachments"


@dataclass(frozen=True)
class TicketFile:
    """A stored file as an extension names it."""
    file_url: str
    file_name: str
    content_type: str


@dataclass(frozen=True)
class LoadedFile:
    file: TicketFile
    content: bytes


async def load_files(files: List[TicketFile]) -> List[LoadedFile]:
    """Read them once, however many customers they go to. One that can't be
    read is left out: the message still goes."""
    loaded = []
    for file in files:
        try:
            loaded.append(LoadedFile(file, await load_upload(file.file_url)))
        except Exception as e:
            logger.error(f"Ticket file {file.file_name} could not be read: {e}")
    return loaded


def fit_email(files: List[LoadedFile]) -> List[LoadedFile]:
    """The files that fit in one email, in order."""
    fitting, total = [], 0
    for loaded in files:
        if total + len(loaded.content) <= MAX_EMAIL_FILES_BYTES:
            fitting.append(loaded)
            total += len(loaded.content)
    return fitting


def attach_to_email(message: EmailMessage, files: List[LoadedFile]) -> None:
    for loaded in files:
        maintype, _, subtype = loaded.file.content_type.partition("/")
        message.add_attachment(loaded.content, maintype=maintype, subtype=subtype,
                               filename=loaded.file.file_name)


async def attach_to_chat(db: Session, message: ChatHistory, files: List[LoadedFile]) -> List[dict]:
    """Give a stored chat message its own copies, as the chat's files are
    deleted with the chat. Returns them as the widget takes them."""
    attached = []
    for loaded in files:
        attachment = await _copy_to_chat(db, message, loaded)
        if attachment is not None:
            attached.append(attachment)
    return attached


async def _copy_to_chat(db: Session, message: ChatHistory, loaded: LoadedFile) -> Optional[dict]:
    file, stored = loaded.file, None
    extension = file.file_name.rpartition(".")[2].lower()
    try:
        stored = await store_upload(loaded.content, f"{CHAT_FOLDER}/{message.organization_id}",
                                    f"{uuid4()}.{extension}", file.content_type)
        with db.begin_nested():
            db.add(FileAttachment(
                file_url=stored, filename=file.file_name, content_type=file.content_type,
                file_size=len(loaded.content), chat_history_id=message.id,
                organization_id=message.organization_id))
    except Exception as e:
        logger.error(f"Ticket file {file.file_name} could not be added to the chat: {e}")
        if stored:
            await delete_upload(stored)
        return None
    return {
        "filename": file.file_name,
        "file_url": await resolve_public_url(stored),
        "content_type": file.content_type,
        "file_size": len(loaded.content),
    }
