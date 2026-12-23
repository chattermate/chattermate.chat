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

The help center for the team, inside the dashboard: every signed-in member of
the org can read its published articles and ask its AI, whatever their role and
whether or not the public site is published.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.database import get_db
from app.models.help_center import HelpCenterSettings
from app.models.schemas.help_center_reader import (
    ReaderAnswer,
    ReaderArticle,
    ReaderAskRequest,
    ReaderHome,
    ReaderSite,
)
from app.models.user import User
from app.repositories.help_center import HelpCenterRepository
from app.services.help_center_access import check_help_center_access
from app.services.help_center_ask import ask_help_center
from app.services.help_center_public import ask_available
from app.services.help_center_reader import reader_article, reader_topics
from app.services.widget_help_center import help_center_url

router = APIRouter(prefix="/reader")

SEARCH_MAX_CHARS = 200


def _help_center(db: Session, user: User) -> Optional[HelpCenterSettings]:
    """The org's help center (None before it is set up), on a plan that has it."""
    check_help_center_access(db, user.organization_id)
    return HelpCenterRepository(db).get_by_org(user.organization_id)


@router.get("", response_model=ReaderHome)
def reader_home(
    q: Optional[str] = Query(default=None, max_length=SEARCH_MAX_CHARS),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _help_center(db, current_user)
    if row is None:
        return ReaderHome(topics=[], can_ask=False)
    return ReaderHome(
        topics=reader_topics(db, row, (q or "").strip() or None),
        can_ask=ask_available(row),
    )


@router.get("/site", response_model=ReaderSite)
def reader_site(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The public site's address when it is live for visitors, else null (the
    widget preview shows its help center row from this)."""
    return ReaderSite(url=help_center_url(db, current_user.organization_id))


@router.get("/articles/{slug}", response_model=ReaderArticle)
def reader_article_page(
    slug: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    row = _help_center(db, current_user)
    site = help_center_url(db, current_user.organization_id) if row else None
    article = reader_article(db, row, slug, site) if row else None
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


@router.post("/ask", response_model=ReaderAnswer)
async def reader_ask(
    payload: ReaderAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _help_center(db, current_user)
    if row is None:
        raise HTTPException(status_code=404, detail="AI answers are not enabled")
    answer = await ask_help_center(db, row, payload.question, f"user:{current_user.id}")
    return ReaderAnswer(answer=answer)
