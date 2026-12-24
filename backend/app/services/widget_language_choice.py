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

The widget language a business picked for an agent, as customization_metadata.language
holds it. Imports nothing of ours: what serves the packs (widget_language.py) and what
provides them both need it, and must not wait on each other.
"""

import re
from typing import Any, Optional

LANGUAGE_KEY = 'language'
ENGLISH = 'en'
AUTO = 'auto'
# "auto", or a language with an optional region or script ("fr", "pt-BR", "zh-CN")
_CHOICE = re.compile(r'^(auto|[a-z]{2,3}(-[A-Za-z0-9]{2,8})?)$')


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
