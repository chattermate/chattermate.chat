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

Files on imported messages, put in this install's own file storage (local
uploads or S3, whichever it is set up with), through the same checks as a
file a customer sends: type, size and content.

Only files the fetch step downloaded can be imported. A Data Export CSV names
a file at most by a link, which is kept in the message text.
"""

import asyncio
import mimetypes
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.services.file_upload_service import FileUploadService
from scripts.respondio_import.records import CUSTOMER, Attachment
from scripts.respondio_import.report import Tally

STORED = "stored"
WOULD_STORE = "would be stored"


class AttachmentStore:
    def __init__(self, db: Session, organization_id, folder: Optional[Path], tally: Tally, dry_run: bool):
        self.db = db
        self.organization_id = organization_id
        self.folder = Path(folder).resolve() if folder else None
        self.tally = tally
        self.dry_run = dry_run
        self._loop = asyncio.new_event_loop()

    def close(self) -> None:
        self._loop.close()

    def _local_file(self, attachment: Attachment) -> Optional[Path]:
        """The downloaded file, only from inside the fetched folder."""
        if not attachment.path or self.folder is None:
            return None
        candidate = (self.folder / attachment.path).resolve()
        if self.folder not in candidate.parents or not candidate.is_file():
            return None
        return candidate

    def add(self, message: ChatHistory, attachment: Attachment, row: int) -> bool:
        """Store one file on the message (already flushed, so it has an id).
        False, with the reason reported, when it can't be."""
        path = self._local_file(attachment)
        if path is None:
            reason = ("not downloaded (only the API fetch downloads files)" if not attachment.path
                      else "downloaded file missing from the fetched folder")
            self.tally.skip(reason, row)
            return False
        filename = attachment.filename or path.name
        content_type = attachment.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        content = path.read_bytes()
        try:
            FileUploadService.check_type(filename, content_type)
            FileUploadService.check_content(filename, content_type, content)
        except ValueError as e:
            self.tally.skip(f"not accepted: {e}", row)
            return False
        if self.dry_run:
            self.tally.add(WOULD_STORE)
            return True
        try:
            stored = self._loop.run_until_complete(
                FileUploadService.store_file(content, filename, content_type, str(self.organization_id)))
        except ValueError as e:
            self.tally.skip(f"could not be stored: {e}", row)
            return False
        self.db.add(FileAttachment(
            file_url=stored["file_url"],
            filename=stored["filename"],
            content_type=stored["content_type"],
            file_size=stored["size"],
            chat_history_id=message.id,
            organization_id=self.organization_id,
            uploaded_by_customer_id=message.customer_id if message.message_type == CUSTOMER else None,
        ))
        self.tally.add(STORED)
        return True
