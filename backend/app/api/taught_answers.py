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

Train your AI: the answers a business teaches an agent.
"""

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.auth import require_any_permission
from app.database import get_db
from app.models.schemas.taught_answer import (
    TaughtAnswerCreate, TaughtAnswerLimits, TaughtAnswerList, TaughtAnswerOut, TaughtAnswerUpdate,
)
from app.models.taught_answer import TaughtAnswer
from app.models.user import User
from app.repositories.taught_answer import TaughtAnswerRepository
from app.services import taught_answers
from app.services.agent_ownership import get_owned_agent
from app.services.taught_answers import TeachRefused

router = APIRouter()

can_teach = require_any_permission("manage_agents", "manage_knowledge")
can_read = require_any_permission("view_agents", "manage_agents", "manage_knowledge")


def _out(db: Session, answers: List[TaughtAnswer]) -> List[TaughtAnswerOut]:
    names = TaughtAnswerRepository(db).editor_names(answers)
    return [TaughtAnswerOut.model_validate(a).model_copy(update={"updated_by_name": names.get(a.updated_by)})
            for a in answers]


def _http_error(db: Session, refused: TeachRefused) -> HTTPException:
    # Drop the half-made change and the row lock before reading the current answer
    db.rollback()
    detail = {"code": refused.code, "message": refused.message}
    if refused.current is not None:
        detail["current"] = _out(db, [refused.current])[0].model_dump(mode="json")
    return HTTPException(status_code=refused.status, detail=detail)


@router.get("/{agent_id}/taught-answers", response_model=TaughtAnswerList)
def list_taught_answers(agent_id: UUID, current_user: User = Depends(can_read), db: Session = Depends(get_db)):
    get_owned_agent(db, agent_id, current_user.organization_id)
    answers = TaughtAnswerRepository(db).list_for_agent(agent_id)
    return TaughtAnswerList(items=_out(db, answers), limits=TaughtAnswerLimits())


@router.post("/{agent_id}/taught-answers", response_model=TaughtAnswerOut, status_code=status.HTTP_201_CREATED)
def teach_answer(agent_id: UUID, data: TaughtAnswerCreate,
                 current_user: User = Depends(can_teach), db: Session = Depends(get_db)):
    try:
        return _out(db, [taught_answers.teach(db, agent_id, current_user, data)])[0]
    except TeachRefused as refused:
        raise _http_error(db, refused)


@router.patch("/{agent_id}/taught-answers/{answer_id}", response_model=TaughtAnswerOut)
def change_taught_answer(agent_id: UUID, answer_id: UUID, data: TaughtAnswerUpdate,
                         current_user: User = Depends(can_teach), db: Session = Depends(get_db)):
    try:
        return _out(db, [taught_answers.change(db, agent_id, answer_id, current_user, data)])[0]
    except TeachRefused as refused:
        raise _http_error(db, refused)


@router.delete("/{agent_id}/taught-answers/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_taught_answer(agent_id: UUID, answer_id: UUID,
                         current_user: User = Depends(can_teach), db: Session = Depends(get_db)):
    try:
        taught_answers.forget(db, agent_id, answer_id, current_user)
    except TeachRefused as refused:
        raise _http_error(db, refused)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
