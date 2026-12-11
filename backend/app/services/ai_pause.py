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

Keeping the AI quiet in a conversation the team is answering outside
ChatterMate (from the channel's own app), where there is no takeover to say so.
It ends by itself, or when someone hands the chat back to the AI. Nobody holds
a paused chat, so it doesn't sit in the team's waiting queue.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.session_to_agent import SessionToAgent

# "Until someone hands it back": a date no conversation reaches, rather than a
# second column for a pause without an end. The frontend reads it as no end
# (utils/chatState.ts).
NO_END = datetime(9999, 12, 31, tzinfo=timezone.utc)


def is_paused(session: SessionToAgent) -> bool:
    """Whether the AI is paused in this conversation, as loaded."""
    return _in_future(session.ai_paused_until)


def is_paused_now(db: Session, session_id: UUID | str) -> bool:
    """Whether it is paused at this moment, read again: it may have been paused
    while the AI was writing its reply."""
    return _in_future(
        db.query(SessionToAgent.ai_paused_until)
        .filter(SessionToAgent.session_id == UUID(str(session_id))).scalar())


def pause(db: Session, session: SessionToAgent, until: datetime) -> None:
    """Pause the AI until then. Never shortens a pause: events from the
    platform can arrive out of order."""
    if session.ai_paused_until is None or _utc(session.ai_paused_until) < until:
        session.ai_paused_until = until
        db.commit()


def resume(db: Session, session: SessionToAgent) -> None:
    if session.ai_paused_until is not None:
        session.ai_paused_until = None
        db.commit()


def _in_future(moment: Optional[datetime]) -> bool:
    return moment is not None and _utc(moment) > datetime.now(timezone.utc)


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
