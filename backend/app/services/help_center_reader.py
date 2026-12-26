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

The help center's published articles for the team's reader in the dashboard.
Built from the same helpers as the public site, whether or not that site is
published, so a help center can be kept for the team alone.
"""

from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.help_center import HelpCenterSettings
from app.models.schemas.help_center_reader import (
    ReaderArticle,
    ReaderArticleLink,
    ReaderArticleSummary,
    ReaderTopic,
)
from app.services.help_center_content import excerpt, read_time_label, render_article_html
from app.services.help_center_public import (
    category_colors,
    get_published_article,
    published_faq_groups,
    related_articles,
)
from app.services.help_center_seo import article_url
from app.services.rich_media import article_embeds

# The dashboard route articles live under; links between articles point here
READER_PATH = "/help-center"


def reader_topics(db: Session, row: HelpCenterSettings, search: Optional[str] = None) -> List[ReaderTopic]:
    """Published articles by topic, in the public site's order and colors."""
    # Only articles with an address can be opened
    groups = [(name, [faq for faq in faqs if faq.slug]) for name, faqs in published_faq_groups(db, row, search=search)]
    groups = [(name, faqs) for name, faqs in groups if faqs]
    colors = category_colors(name for name, _ in groups)
    return [
        ReaderTopic(
            name=name,
            color=colors[name],
            articles=[
                ReaderArticleSummary(slug=faq.slug, question=faq.question, excerpt=excerpt(faq.answer))
                for faq in faqs
            ],
        )
        for name, faqs in groups
    ]


def reader_article(
    db: Session, row: HelpCenterSettings, slug: str, site: Optional[str] = None
) -> Optional[ReaderArticle]:
    """One published article. `site` is the public site's address while it is
    live for visitors; the article's own address there comes with it then."""
    faq = get_published_article(db, row, slug)
    if not faq:
        return None
    return ReaderArticle(
        slug=faq.slug,
        question=faq.question,
        category=faq.category,
        answer_html=render_article_html(faq.answer, base_path=READER_PATH,
                                        embeds=article_embeds(db, row.organization_id)),
        read_time=read_time_label(faq.answer),
        public_url=article_url(site, faq) if site else None,
        related=[
            ReaderArticleLink(slug=other.slug, question=other.question)
            for other in related_articles(db, row, faq) if other.slug
        ],
    )
