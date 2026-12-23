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

What a visitor's message is about, when the widget knows: one product they
picked in the chat, or the store in general. Without it, "this" means the page
they are on (visitor_page.py). It comes from the visitor's browser: only a
product's handle is taken from it, and the agent reads that as fenced data.
"""

import re
from typing import Any, Optional

from app.agents.guardrail_policy import visitor_data_block
from app.services.visitor_page import PRODUCT_HANDLE_PATTERN, PRODUCT_SEARCH_HINT

# The socket session key it is kept under for this turn, and the key it is
# stored under in the message's attributes
ABOUT_SESSION_KEY = 'message_about'
ABOUT_ATTRIBUTE = 'about'

PRODUCT = 'product'
STORE = 'store'
ABOUT_LABEL = "PRODUCT ASKED ABOUT"

_HANDLE = re.compile(PRODUCT_HANDLE_PATTERN)


def clean_about(value: Any) -> Optional[dict]:
    """The widget's {kind, handle}, validated; None when it says nothing usable."""
    if not isinstance(value, dict):
        return None
    if value.get('kind') == STORE:
        return {'kind': STORE}
    handle = value.get('handle')
    if value.get('kind') != PRODUCT or not isinstance(handle, str) or not _HANDLE.fullmatch(handle):
        return None
    return {'kind': PRODUCT, 'handle': handle.lower()}


def set_about(session: dict, value: Any) -> None:
    """Keep what this message is about for its turn; an earlier message's never lingers."""
    about = clean_about(value)
    if about:
        session[ABOUT_SESSION_KEY] = about
    else:
        session.pop(ABOUT_SESSION_KEY, None)


def about_attributes(session: dict) -> dict:
    """The part of the visitor's stored message that says what it is about."""
    about = session.get(ABOUT_SESSION_KEY)
    return {ABOUT_ATTRIBUTE: about} if about else {}


def about_context(about: Optional[dict]) -> Optional[str]:
    """Prompt text telling the agent what the visitor's message is about."""
    if not about:
        return None
    if about['kind'] == STORE:
        return ("The customer's message is about the store in general, not about one product "
                "or the page they are on.")
    return ("The customer picked one of the store's products in the chat, and their message is about it. "
            "When they ask about \"this\" or \"it\" without naming anything, they mean this product, "
            "not the page they are on.\n"
            + visitor_data_block(ABOUT_LABEL, f"Product handle: {about['handle']}")
            + f"\n{PRODUCT_SEARCH_HINT}")
