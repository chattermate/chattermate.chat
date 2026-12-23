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

Extension point: media beyond the pictures in an article and the files in a chat.

An installed extension may play embeds in help center articles, let an answer
show media from the page it was written from, and add kinds of files a chat
takes. It decides per organization. Without one an article is Markdown and
pictures, an answer is text, and a chat takes the core's own files.

A failing extension costs only what it adds: the article, the answer, the
crawl or the message goes on without it.
"""

from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple, TypeVar

from bs4 import BeautifulSoup, Tag
from markdown.extensions import Extension
from sqlalchemy.orm import Session

from app.core.enterprise_hooks import enterprise_hook
from app.core.logger import get_logger
from app.services.file_kinds import FileKind

logger = get_logger(__name__)

EXTENSION_MODULE = "app.enterprise.rich_media.extension"
EXTENSION_NAME = "EXTENSION"

# The metadata key a page's media is kept under with its knowledge
MEDIA_META_KEY = "media"
# What an imported page's embeds are swapped for, and the attribute with their
# Markdown (faq_article_import.py)
EMBED_TAG = "cm-embed"
EMBED_MARKDOWN = "markdown"

T = TypeVar("T")


class ArticleEmbeds(Protocol):
    """The embeds of one article, for one render."""

    # Leaves a placeholder in the Markdown's HTML for each embed
    markdown_extension: Extension
    # What the page may frame while showing them
    frame_origins: Tuple[str, ...]

    def finish(self, clean_html: str) -> str:
        """The article's HTML, already sanitized, with every placeholder replaced.
        Added after the sanitizer: built from parsed parts, never author markup."""
        ...


class RichMedia(Protocol):
    def article_embeds(self, db: Session, organization_id: Any) -> ArticleEmbeds: ...

    def plain_text_extension(self) -> Extension:
        """Leaves embeds out of an article's plain text."""
        ...

    def mark_imported_embeds(self, soup: BeautifulSoup, base_url: str) -> None:
        """Swap the embeds of a page being imported for EMBED_TAG elements."""
        ...

    def keep_page_embeds(self, soup: BeautifulSoup) -> None:
        """Keep a learned page's embeds through its clean-up, for page_media."""
        ...

    def page_media(self, node: Tag, base_url: Optional[str], title: str) -> List[Dict[str, str]]:
        """What an answer from this page may show, as stored under MEDIA_META_KEY."""
        ...

    async def answer_files(self, adapter: Any, media: Any) -> List[Any]:
        """A reply's media as OutboundFiles for a messaging channel."""
        ...

    # Every kind the extension knows, whatever the plan: how a file is checked
    file_kinds: Tuple[FileKind, ...]

    def file_kinds_for(self, db: Session, organization_id: Any) -> Tuple[FileKind, ...]:
        """The kinds this organization's chats may send."""
        ...


def _ask(what: str, question: Callable[[RichMedia], T], otherwise: T) -> T:
    try:
        extension = enterprise_hook(EXTENSION_MODULE, EXTENSION_NAME)
        return otherwise if extension is None else question(extension)
    except Exception as e:
        logger.error(f"Rich media extension failed ({what}): {e}")
        return otherwise


def article_embeds(db: Session, organization_id: Any) -> Optional[ArticleEmbeds]:
    """For one render of one article: embeds keep what they found in it."""
    return _ask("article embeds", lambda extension: extension.article_embeds(db, organization_id), None)


def plain_text_extensions() -> List[Extension]:
    return _ask("plain text", lambda extension: [extension.plain_text_extension()], [])


def mark_imported_embeds(soup: BeautifulSoup, base_url: str) -> None:
    # A page can't bring Markdown of its own in our tag
    for element in soup.find_all(EMBED_TAG):
        element.decompose()
    _ask("import", lambda extension: extension.mark_imported_embeds(soup, base_url), None)


def keep_page_embeds(soup: BeautifulSoup) -> None:
    _ask("page embeds", lambda extension: extension.keep_page_embeds(soup), None)


def page_media(node: Tag, base_url: Optional[str], title: str = "") -> List[Dict[str, str]]:
    return _ask("page media", lambda extension: extension.page_media(node, base_url, title), [])


async def answer_files(adapter: Any, media: Any) -> List[Any]:
    try:
        extension = enterprise_hook(EXTENSION_MODULE, EXTENSION_NAME)
        return [] if extension is None else await extension.answer_files(adapter, media)
    except Exception as e:
        logger.error(f"Rich media extension failed (answer files): {e}")
        return []


def known_file_kinds() -> Tuple[FileKind, ...]:
    return _ask("file kinds", lambda extension: tuple(extension.file_kinds), ())


def file_kinds(db: Session, organization_id: Any) -> Tuple[FileKind, ...]:
    return _ask("file kinds", lambda extension: extension.file_kinds_for(db, organization_id), ())
