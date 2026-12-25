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

Teaching an agent: the rules an answer must pass before the AI uses it.

Every switched-on answer goes into the prompt, so there is a cap on how many
there are and how much text they add. Saving past it is refused: dropping some
quietly would leave the owner thinking the AI knows something it doesn't.
"""

import unicodedata
from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.schemas.taught_answer import TaughtAnswerCreate, TaughtAnswerUpdate
from app.models.taught_answer import TaughtAnswer
from app.models.user import User
from app.repositories.taught_answer import TaughtAnswerRepository
from app.services.agent_ownership import get_owned_agent
from app.utils.guardrails import detect_injection

# Letters, numbers, the vowel signs of scripts like Bangla (which \w drops), and
# symbols: "in $" and "in €", or C and C++, are different questions
_WORD_CATEGORIES = ("L", "N", "M", "S")


class TeachRefused(Exception):
    """Why an answer wasn't saved. `code` is for the page, `message` for the person."""

    def __init__(self, status: int, code: str, message: str, current: Optional[TaughtAnswer] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        # The answer that is in the way: the one already taught, or as it is now
        self.current = current


def _same_question(a: str, b: str) -> bool:
    return _normalized(a) == _normalized(b)


def _normalized(text: str) -> str:
    words = "".join(c if unicodedata.category(c).startswith(_WORD_CATEGORIES) else " " for c in text)
    # A question of only punctuation or emoji has no words: compare it as written
    return " ".join(words.casefold().split()) or text.strip()


def _size(answer: TaughtAnswer) -> int:
    return len(answer.question) + len(answer.answer)


def _check_text(*texts: Optional[str]) -> None:
    if any(detect_injection(text).triggered for text in texts if text):
        raise TeachRefused(422, "unsafe_text",
                           "This reads like a command to the AI, not an answer. Write it another way.")


def _check_fits(candidate: TaughtAnswer, others: List[TaughtAnswer]) -> None:
    """The question is new, and the switched-on text stays within the cap."""
    taught = next((a for a in others if _same_question(a.question, candidate.question)), None)
    if taught is not None:
        raise TeachRefused(409, "already_taught", "You already taught an answer for this.", taught)
    if not candidate.enabled:
        return
    if _size(candidate) + sum(_size(a) for a in others if a.enabled) > settings.TAUGHT_ANSWERS_TOTAL_CHARS:
        raise TeachRefused(409, "no_room", "Your answers are too long together. Shorten one or switch one off.")


def _owned(repo: TaughtAnswerRepository, agent_id: UUID, answer_id: UUID) -> TaughtAnswer:
    answer = repo.get(agent_id, answer_id)
    if answer is None:
        raise TeachRefused(404, "deleted", "Someone deleted this answer.")
    return answer


def teach(db: Session, agent_id: UUID, user: User, data: TaughtAnswerCreate) -> TaughtAnswer:
    # The agent's row is locked for every write, so two saves can't both pass the caps
    get_owned_agent(db, agent_id, user.organization_id, for_update=True)
    _check_text(data.question, data.answer)
    repo = TaughtAnswerRepository(db)
    others = repo.list_for_agent(agent_id)
    answer = TaughtAnswer(agent_id=agent_id, organization_id=user.organization_id,
                          updated_by=user.id, **data.model_dump())
    # Before the count: "edit that one" helps more than "you have too many"
    _check_fits(answer, others)
    if len(others) >= settings.TAUGHT_ANSWERS_MAX:
        raise TeachRefused(409, "too_many",
                           f"You can teach {settings.TAUGHT_ANSWERS_MAX} answers. Delete one to add another.")
    return repo.save(answer)


def change(db: Session, agent_id: UUID, answer_id: UUID, user: User, data: TaughtAnswerUpdate) -> TaughtAnswer:
    get_owned_agent(db, agent_id, user.organization_id, for_update=True)
    repo = TaughtAnswerRepository(db)
    answer = _owned(repo, agent_id, answer_id)
    if answer.version != data.version:
        raise TeachRefused(409, "changed", "Someone changed this answer.", answer)
    changes = data.model_dump(exclude={"version"}, exclude_none=True)
    _check_text(changes.get("question"), changes.get("answer"))
    others = [a for a in repo.list_for_agent(agent_id) if a.id != answer.id]
    for field, value in changes.items():
        setattr(answer, field, value)
    _check_fits(answer, others)
    answer.version += 1
    answer.updated_by = user.id
    return repo.save(answer)


def forget(db: Session, agent_id: UUID, answer_id: UUID, user: User) -> None:
    get_owned_agent(db, agent_id, user.organization_id, for_update=True)
    repo = TaughtAnswerRepository(db)
    repo.delete(_owned(repo, agent_id, answer_id))
