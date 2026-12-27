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

Answer options an agent can turn on for the redesigned widget, kept in
customization_metadata.answers so they need no migration:
- `follow_ups`: up to three follow-up questions under an answer.
- `media`: pictures and videos from the page an answer was written from.
"""

from typing import Any, List, Optional

from app.channels.interactive_limits import WIDGET_FOLLOW_UP_LIMITS, InteractiveLimits

ANSWERS_KEY = 'answers'
FOLLOW_UPS_KEY = 'follow_ups'
MEDIA_KEY = 'media'


def offers_follow_ups(agent: Any) -> bool:
    """Whether the agent turned follow-up chips on."""
    customization = getattr(agent, 'customization', None)
    return _turned_on(getattr(customization, 'customization_metadata', None), FOLLOW_UPS_KEY)


def shows_page_media(customization_metadata: Any) -> bool:
    """Whether the agent's answers show media from their pages."""
    return _turned_on(customization_metadata, MEDIA_KEY)


def _turned_on(customization_metadata: Any, key: str) -> bool:
    answers = customization_metadata.get(ANSWERS_KEY) if isinstance(customization_metadata, dict) else None
    return isinstance(answers, dict) and answers.get(key) is True


def follow_up_limits(offered: bool) -> Optional[InteractiveLimits]:
    """The reply schema's choice limits for a session: None leaves it unchanged."""
    return WIDGET_FOLLOW_UP_LIMITS if offered else None


def widget_choices(response: Any) -> List[str]:
    """The reply's follow-up choices as the widget shows them: at most three, each
    short enough for a chip. A longer one is dropped, not cut: its text is what a
    tap sends."""
    limits = WIDGET_FOLLOW_UP_LIMITS
    choices = getattr(response, 'quick_replies', None) or []
    kept = [c.strip() for c in choices if isinstance(c, str) and c.strip()]
    return [c for c in kept if len(c) <= limits.button_title_max][:limits.max_buttons]
