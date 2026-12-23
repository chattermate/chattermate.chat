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

When a visitor may send files to an agent, and which files a chat with it takes.
"""

from typing import Any, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.models.chat_history import ChatHistory
from app.services import rich_media
from app.services.file_kinds import FileKind
from app.services.file_upload_service import FileUploadService

NOT_ALLOWED = "Attachments are not allowed for this agent"
NOT_HANDED_OVER = "Attachments are only available when the chat is handed over to a human agent"


def attachment_refusal(db: Session, agent: Optional[Agent], session_id: str) -> Optional[str]:
    """Why a visitor can't send a file in this conversation, or None when they
    can: the agent takes files, and a person has replied."""
    if agent and not agent.allow_attachments:
        return NOT_ALLOWED
    person_replied = db.query(ChatHistory.id).filter(
        ChatHistory.session_id == session_id,
        ChatHistory.message_type == 'agent',
    ).first()
    return None if person_replied else NOT_HANDED_OVER


def _categories(allowed: Optional[List[str]]) -> Set[str]:
    """Agent.allowed_attachment_types as a set; empty: every one."""
    return {category.lower() for category in allowed or []}


def added_file_kinds(db: Session, organization_id: Any, allowed: Optional[List[str]]) -> Tuple[FileKind, ...]:
    """The kinds of files beyond the core's own that a chat takes: what the
    organization has (rich_media.py), within the agent's `allowed` types."""
    chosen = _categories(allowed)
    return tuple(kind for kind in rich_media.file_kinds(db, organization_id)
                 if not chosen or kind.category in chosen)


def attachment_types(db: Session, organization_id: Any, agent: Optional[Agent]) -> Set[str]:
    """The MIME types a chat with this agent takes, from either side."""
    allowed = agent.allowed_attachment_types if agent else None
    added = {mime for kind in added_file_kinds(db, organization_id, allowed) for mime in kind.types.values()}
    chosen = _categories(allowed)
    of_the_core = chosen - {kind.category for kind in rich_media.known_file_kinds()}
    if chosen and not of_the_core:
        # Only added kinds are chosen: losing those must not open up all the rest
        return added
    return FileUploadService.get_allowed_types_for_agent(sorted(of_the_core)) | added
