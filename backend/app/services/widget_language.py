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

The language the widget is shown in. An agent stores its choice in
customization_metadata.language: a language code, or "auto" for the visitor's
browser language. English is built into the widget; the words for any other come
as a pack with the widget's start-up data (frontend webclient/widget-language.ts),
from an installed provider. Without one, or when it has no pack for the choice,
the widget is English. The server's own English texts are shown in the
widget's language; one already sent in the customer's (notice_language.py) stays as it is.
"""

from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.services.widget_language_choice import chosen_language

logger = get_logger(__name__)

LanguagePack = Callable[[Session, Any, str, Optional[str]], Optional[dict]]

try:
    from app.enterprise.services.widget_language import language_pack as _installed_pack
except ImportError:
    _installed_pack = None


def visitor_pack(db: Session, agent: Any, accept_language: Optional[str] = None,
                 provider: Optional[LanguagePack] = None) -> Optional[dict]:
    """The pack the widget is shown with for this visitor, or None for English.
    `accept_language` (the visitor's browser) settles "auto". A failing provider
    leaves the widget English: a pack must never stop a chat from opening."""
    provider = provider or _installed_pack
    customization = getattr(agent, 'customization', None)
    choice = chosen_language(getattr(customization, 'customization_metadata', None))
    if not choice or provider is None:
        return None
    try:
        # A savepoint: a failed lookup must not leave the request's session unusable
        with db.begin_nested():
            return provider(db, agent.organization_id, choice, accept_language)
    except Exception:
        logger.exception("Widget language pack failed for agent %s", getattr(agent, 'id', None))
        return None


def loader_words(pack: Optional[dict]) -> Optional[dict]:
    """The embed loader's share of a pack (its launcher labels, shell and error card)."""
    copy = (pack or {}).get('copy')
    words = copy.get('loader') if isinstance(copy, dict) else None
    return words if isinstance(words, dict) else None
