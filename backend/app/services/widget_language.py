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
the widget is English. The server's own texts stay English: the team reads the
same conversation, and the widget shows them in its language.
"""

import re
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.core.logger import get_logger

logger = get_logger(__name__)

LANGUAGE_KEY = 'language'
ENGLISH = 'en'
AUTO = 'auto'
# "auto", or a language with an optional region or script ("fr", "pt-BR", "zh-CN")
_CHOICE = re.compile(r'^(auto|[a-z]{2,3}(-[A-Za-z0-9]{2,8})?)$')

LanguagePack = Callable[[Session, Any, str, Optional[str]], Optional[dict]]

try:
    from app.enterprise.services.widget_language import language_pack as _installed_pack
except ImportError:
    _installed_pack = None


def validate_choice(value: Any) -> Optional[str]:
    """The stored choice as written, or ValueError. None or "" clears it (English)."""
    if value is None or value == '':
        return None
    if not isinstance(value, str) or not _CHOICE.match(value):
        raise ValueError("language must be 'auto' or a language code such as 'fr' or 'pt-BR'")
    return value


def chosen_language(metadata: Optional[dict]) -> Optional[str]:
    """The agent's choice, when it asks for anything but English."""
    value = (metadata or {}).get(LANGUAGE_KEY)
    if not isinstance(value, str) or not _CHOICE.match(value) or value == ENGLISH:
        return None
    return value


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
