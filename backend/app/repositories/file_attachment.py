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

from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.models.file_attachment import FileAttachment
from typing import List, Optional
from datetime import datetime
from uuid import UUID

# Belongs to no message yet. Give another record its own link to an attachment
# (a ticket, say) and add it here, or its files are cleared away as unsent.
_IS_HELD = FileAttachment.chat_history_id.is_(None)


class FileAttachmentRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_attachment(
        self,
        file_url: str,
        filename: str,
        content_type: str,
        file_size: int,
        organization_id: UUID,
        chat_history_id: Optional[int] = None,
        uploaded_by_user_id: Optional[UUID] = None,
        uploaded_by_customer_id: Optional[UUID] = None
    ) -> FileAttachment:
        """Create a new file attachment record"""
        attachment = FileAttachment(
            file_url=file_url,
            filename=filename,
            content_type=content_type,
            file_size=file_size,
            chat_history_id=chat_history_id,
            organization_id=organization_id,
            uploaded_by_user_id=uploaded_by_user_id,
            uploaded_by_customer_id=uploaded_by_customer_id
        )
        self.db.add(attachment)
        self.db.commit()
        self.db.refresh(attachment)
        return attachment

    def get_attachment(self, attachment_id: int) -> Optional[FileAttachment]:
        """Get a file attachment by ID"""
        return self.db.query(FileAttachment).filter(
            FileAttachment.id == attachment_id
        ).first()

    def get_attachments_by_chat_history(
        self, chat_history_id: int
    ) -> List[FileAttachment]:
        """Get all attachments for a chat message"""
        return self.db.query(FileAttachment).filter(
            FileAttachment.chat_history_id == chat_history_id
        ).all()

    def get_attachments_by_organization(
        self, organization_id: UUID, limit: int = 100
    ) -> List[FileAttachment]:
        """Get all attachments for an organization"""
        return self.db.query(FileAttachment).filter(
            FileAttachment.organization_id == organization_id
        ).order_by(FileAttachment.created_at.desc()).limit(limit).all()

    def delete_attachment(self, attachment_id: int) -> bool:
        """Delete a file attachment"""
        attachment = self.get_attachment(attachment_id)
        if attachment:
            self.db.delete(attachment)
            self.db.commit()
            return True
        return False

    def link_attachment_to_message(
        self, attachment_id: int, chat_history_id: int
    ) -> Optional[FileAttachment]:
        """Link an existing attachment to a chat message"""
        attachment = self.get_attachment(attachment_id)
        if attachment:
            attachment.chat_history_id = chat_history_id
            self.db.commit()
            self.db.refresh(attachment)
            return attachment
        return None

    # --- Held uploads: stored ahead of the message they will go with, so they
    # belong to no message yet (see app.services.held_uploads) ---

    def _held(self, organization_id: UUID, user_id: Optional[UUID], customer_id: Optional[UUID]):
        """One person's held files. An upload with neither owner is nobody's."""
        return self.db.query(FileAttachment).filter(
            _IS_HELD,
            FileAttachment.organization_id == organization_id,
            FileAttachment.uploaded_by_user_id == user_id,
            FileAttachment.uploaded_by_customer_id == customer_id,
            or_(FileAttachment.uploaded_by_user_id.isnot(None),
                FileAttachment.uploaded_by_customer_id.isnot(None)),
        )

    def get_held(self, ids: List[int], organization_id: UUID, user_id: Optional[UUID],
                 customer_id: Optional[UUID]) -> List[FileAttachment]:
        return self._held(organization_id, user_id, customer_id).filter(FileAttachment.id.in_(ids)).all()

    def claim_held(self, attachment_id: int, chat_history_id: int) -> bool:
        """Give a held file to a message, in the caller's transaction. False
        when another message took it first."""
        return self.db.query(FileAttachment).filter(
            FileAttachment.id == attachment_id,
            _IS_HELD,
        ).update({FileAttachment.chat_history_id: chat_history_id}, synchronize_session=False) == 1

    def take_held(self, attachment_id: int, organization_id: UUID, user_id: Optional[UUID],
                  customer_id: Optional[UUID]) -> Optional[str]:
        """Remove one held file; its stored URL, still to be deleted from storage."""
        held = self._held(organization_id, user_id, customer_id).filter(
            FileAttachment.id == attachment_id).first()
        return next(iter(self._take([held])), None) if held else None

    def take_held_beyond(self, newest: int, organization_id: UUID, user_id: Optional[UUID],
                         customer_id: Optional[UUID]) -> List[str]:
        """Remove one person's held files except the `newest` latest; their
        stored URLs, still to be deleted from storage."""
        return self._take(self._held(organization_id, user_id, customer_id).order_by(
            FileAttachment.id.desc()).offset(newest).all())

    def take_stale_held(self, organization_id: UUID, before: datetime) -> List[str]:
        """Remove the organization's files held since before then; their stored
        URLs, still to be deleted from storage."""
        return self._take(self.db.query(FileAttachment).filter(
            _IS_HELD,
            FileAttachment.organization_id == organization_id,
            FileAttachment.created_at < before,
        ).all())

    def _take(self, held: List[FileAttachment]) -> List[str]:
        """Deletes only what is still held: a message may claim one meanwhile."""
        taken = [attachment.file_url for attachment in held
                 if self.db.query(FileAttachment).filter(
                     FileAttachment.id == attachment.id, _IS_HELD,
                 ).delete(synchronize_session=False)]
        self.db.commit()
        return taken
