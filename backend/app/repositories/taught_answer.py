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

Reads and writes of the answers a business taught an agent.
"""

from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.taught_answer import TaughtAnswer
from app.models.user import User


class TaughtAnswerRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_for_agent(self, agent_id: UUID) -> List[TaughtAnswer]:
        """In the order they were taught."""
        return self.db.query(TaughtAnswer).filter(
            TaughtAnswer.agent_id == agent_id
        ).order_by(TaughtAnswer.created_at, TaughtAnswer.id).all()

    def enabled_pairs(self, agent_id: UUID) -> List[Tuple[str, str]]:
        """The (question, answer) pairs the AI uses, in a fixed order so the
        prompt stays cacheable."""
        rows = self.db.query(TaughtAnswer.question, TaughtAnswer.answer).filter(
            TaughtAnswer.agent_id == agent_id, TaughtAnswer.enabled.is_(True)
        ).order_by(TaughtAnswer.created_at, TaughtAnswer.id).all()
        return [(question, answer) for question, answer in rows]

    def get(self, agent_id: UUID, answer_id: UUID) -> Optional[TaughtAnswer]:
        return self.db.query(TaughtAnswer).filter(
            TaughtAnswer.id == answer_id, TaughtAnswer.agent_id == agent_id
        ).first()

    def editor_names(self, answers: List[TaughtAnswer]) -> Dict[UUID, str]:
        ids = {a.updated_by for a in answers if a.updated_by}
        if not ids:
            return {}
        return dict(self.db.query(User.id, User.full_name).filter(User.id.in_(ids)).all())

    def save(self, answer: TaughtAnswer) -> TaughtAnswer:
        self.db.add(answer)
        self.db.commit()
        self.db.refresh(answer)
        return answer

    def delete(self, answer: TaughtAnswer) -> None:
        self.db.delete(answer)
        self.db.commit()
