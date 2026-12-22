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

Which AI setup a reply runs on. Normally the org's active setup; an installed
extension may answer with another one for a single reply (for example the
org's own key once a plan's included replies are used up), and hears about a
reply that failed. Without one, or if it errors, every reply uses the org's
own setup, exactly as before.
"""

import asyncio
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logger import get_logger

try:
    from app.enterprise.ai_fallback.routing import note_reply_failure as _note_failure
    from app.enterprise.ai_fallback.routing import reply_config as _reply_config
except ImportError:
    _reply_config = None
    _note_failure = None

logger = get_logger(__name__)

SESSION_CONFIG_KEY = 'ai_config'


def reply_ai_config(db: Session, organization_id: UUID | str, config):
    """The setup this reply runs on: `config` (the org's), or the one an
    extension picks for it."""
    if _reply_config is None or config is None:
        return config
    try:
        return _reply_config(db, organization_id, config)
    except Exception as e:
        logger.error(f"Reply model choice failed for org {organization_id} (using its own setup): {e}")
        try:
            db.rollback()
        except Exception:
            pass
        return getattr(config, 'primary', config)


def session_for_reply(db: Session, organization_id: UUID | str, session: dict) -> dict:
    """A widget socket's session with this reply's setup in it. A copy when it
    differs, so the socket's stored session keeps the org's own setup."""
    config = session.get(SESSION_CONFIG_KEY)
    chosen = reply_ai_config(db, organization_id, config)
    return session if chosen is config else {**session, SESSION_CONFIG_KEY: chosen}


def _report_failure(organization_id: UUID | str, model_type, error: Exception | None) -> None:
    try:
        _note_failure(organization_id, model_type, error)
    except Exception as e:
        logger.error(f"Could not record a failed reply for org {organization_id}: {e}")


def note_reply_failure(organization_id: UUID | str | None, model_type, error: Exception | None = None) -> None:
    """A reply on `model_type` failed with `error`. Never raises, and never
    holds up the event loop: the extension may read the database."""
    if _note_failure is None or organization_id is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _report_failure(organization_id, model_type, error)
        return
    loop.run_in_executor(None, _report_failure, organization_id, model_type, error)
