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

A chat the AI handed over keeps getting its answers until someone takes it. It
used to go quiet: on the website every question got the same "nobody is
available", on a messaging channel nothing at all. The chat stays in the team's
queue, and the team is still told of each message.

Only the AI's own handovers: a teammate who queued the chat, or a workflow step,
took the AI out on purpose (session_to_agents.ai_answers_while_waiting).
"""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.session_to_agent import SessionStatus, SessionToAgent

# Sent when a chat is queued for the team but nobody has picked it up yet. The
# widget composes an availability-aware line of its own; channels get this.
QUEUED_FOR_HUMAN_NOTICE = (
    "I'm passing this to a member of our team. Someone will reply here shortly."
)


def ai_answers_while_waiting(session: SessionToAgent) -> bool:
    """Whether this chat waits for the team with the AI answering meanwhile."""
    return bool(settings.AGENT_ANSWER_WHILE_WAITING
                and session.ai_answers_while_waiting is True
                and session.status == SessionStatus.TRANSFERRED
                and session.user_id is None)


def person_has_it_now(db: Session, session_id: UUID | str) -> bool:
    """Whether a person holds the chat at this moment, read again: they may have
    taken it while the AI was writing its reply."""
    return db.query(SessionToAgent.user_id).filter(
        SessionToAgent.session_id == UUID(str(session_id))).scalar() is not None
