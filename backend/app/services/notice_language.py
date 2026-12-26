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

The automatic messages we send for the team, in the language the customer writes in.
English is what the code sends; an installed provider has the other languages. Without
one, or when it can't tell the language, the message stays English.
"""

from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.core.logger import get_logger

logger = get_logger(__name__)

NoticeTranslator = Callable[[Session, Any, str], str]

try:
    from app.enterprise.services.notice_language import in_customer_language as _installed_translator
except ImportError:
    _installed_translator = None


def in_customer_language(db: Session, session_id: Any, text: str,
                         translator: Optional[NoticeTranslator] = None) -> str:
    """`text` as the customer of this conversation reads it. A failing provider
    leaves it English: the message matters more than its language."""
    translator = translator or _installed_translator
    if translator is None:
        return text
    try:
        # A savepoint: a failed lookup must not leave the caller's session unusable
        with db.begin_nested():
            return translator(db, session_id, text) or text
    except Exception:
        logger.exception("Could not put the notice for session %s in the customer's language", session_id)
        return text
