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

The help center as the team reads it in the dashboard.
"""

from typing import List, Optional

from pydantic import BaseModel, Field

from app.services.help_center_public import MAX_QUESTION_CHARS


class ReaderArticleLink(BaseModel):
    slug: str
    question: str


class ReaderArticleSummary(ReaderArticleLink):
    excerpt: str


class ReaderTopic(BaseModel):
    name: str
    color: str
    articles: List[ReaderArticleSummary]


class ReaderHome(BaseModel):
    topics: List[ReaderTopic]
    # Ask AI is on for the help center (it needs an agent)
    can_ask: bool


class ReaderArticle(BaseModel):
    slug: str
    question: str
    category: Optional[str] = None
    # Sanitized on the server; links to other articles point at the dashboard
    answer_html: str
    read_time: str
    related: List[ReaderArticleLink]
    # Its address on the public site while that is live for visitors, else None
    public_url: Optional[str] = None


class ReaderSite(BaseModel):
    url: Optional[str] = None


class ReaderAskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION_CHARS)


class ReaderAnswer(BaseModel):
    answer: str
