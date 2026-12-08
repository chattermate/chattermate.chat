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

Finding conversations by what was said in them.

Messages and conversation titles are encrypted at rest (app.core.encryption), so
SQL can't match them: the org's most recent ones are read and decrypted here, and
matched in Python. Ciphertext is read raw and decrypted only for conversations
not matched yet, so a long chat that matches early costs one decrypt, not all.
"""

from typing import Iterable, Optional, Set, Tuple
from uuid import UUID

from sqlalchemy import Text, cast
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import decrypt_value
from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionToAgent

# Shorter terms match nearly every conversation: they'd cost a decrypt of every
# recent message and add every session to the inbox query, for no useful result.
MIN_TERM_LENGTH = 3


def sessions_mentioning(db: Session, organization_id: UUID, term: str,
                        limit: Optional[int] = None) -> Set[UUID]:
    """Conversations in the org whose messages or title contain `term`, ignoring
    case. Reads at most `limit` of the newest messages (and titles). Terms under
    MIN_TERM_LENGTH characters match no messages (customer fields still match)."""
    needle = term.strip().casefold()
    if len(needle) < MIN_TERM_LENGTH:
        return set()
    limit = limit or settings.INBOX_MESSAGE_SEARCH_LIMIT

    # cast(..., Text) reads the stored ciphertext as is, skipping EncryptedText's
    # decrypt-on-load, so each value is decrypted only if it can still matter
    messages = (
        db.query(ChatHistory.session_id, cast(ChatHistory.message, Text))
        .filter(ChatHistory.organization_id == organization_id,
                ChatHistory.session_id.isnot(None))
        .order_by(ChatHistory.created_at.desc())
        .limit(limit)
    )
    titles = (
        db.query(SessionToAgent.session_id, cast(SessionToAgent.title, Text))
        .filter(SessionToAgent.organization_id == organization_id,
                SessionToAgent.title.isnot(None))
        .order_by(SessionToAgent.updated_at.desc())
        .limit(limit)
    )
    matched: Set[UUID] = set()
    _collect(messages, needle, matched)
    _collect(titles, needle, matched)
    return matched


def _collect(rows: Iterable[Tuple[UUID, Optional[str]]], needle: str, matched: Set[UUID]) -> None:
    for session_id, stored in rows:
        if session_id in matched or not stored:
            continue
        text = decrypt_value(stored)
        if text and needle in text.casefold():
            matched.add(session_id)
