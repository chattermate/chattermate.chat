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

Writing an article: the editor's preview, which shows what the published page
will, so the author never has to guess.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import require_permissions
from app.database import get_db
from app.models.schemas.help_center_authoring import ArticlePreview, ArticlePreviewRequest
from app.models.user import User
from app.services.help_center_access import check_help_center_access
from app.services.help_center_content import render_article_html
from app.services.help_center_reader import READER_PATH
from app.services.rich_media import article_embeds

router = APIRouter()


@router.post("/preview", response_model=ArticlePreview)
def preview_article(
    payload: ArticlePreviewRequest,
    current_user: User = Depends(require_permissions("manage_knowledge")),
    db: Session = Depends(get_db),
):
    """An unsaved article body as the published page renders it."""
    check_help_center_access(db, current_user.organization_id)
    embeds = article_embeds(db, current_user.organization_id)
    return ArticlePreview(html=render_article_html(payload.answer, base_path=READER_PATH, embeds=embeds))
