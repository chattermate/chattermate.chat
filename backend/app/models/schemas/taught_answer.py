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

Request and response shapes for Train your AI.
"""

from datetime import datetime
from typing import Annotated, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.config import settings

QuestionText = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=settings.TAUGHT_QUESTION_MAX_CHARS)]
AnswerText = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=settings.TAUGHT_ANSWER_MAX_CHARS)]


class TaughtAnswerCreate(BaseModel):
    question: QuestionText
    answer: AnswerText
    enabled: bool = True


class TaughtAnswerUpdate(BaseModel):
    # The version being changed: refused if someone changed it since
    version: int
    question: Optional[QuestionText] = None
    answer: Optional[AnswerText] = None
    enabled: Optional[bool] = None


class TaughtAnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    question: str
    answer: str
    enabled: bool
    version: int
    updated_at: datetime
    updated_by_name: Optional[str] = None


class TaughtAnswerLimits(BaseModel):
    """What the page counts against, so it never repeats these numbers."""
    question_chars: int = settings.TAUGHT_QUESTION_MAX_CHARS
    answer_chars: int = settings.TAUGHT_ANSWER_MAX_CHARS
    answers: int = settings.TAUGHT_ANSWERS_MAX
    total_chars: int = settings.TAUGHT_ANSWERS_TOTAL_CHARS


class TaughtAnswerList(BaseModel):
    items: List[TaughtAnswerOut]
    limits: TaughtAnswerLimits
