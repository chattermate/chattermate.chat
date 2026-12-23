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

import asyncio
import re
from typing import Any, List, Optional

from app.agents.guardrail_policy import visitor_data_block
from app.core.logger import get_logger
from app.services import reply_ui
from app.services.visitor_page import PAGE_SESSION_KEY, PRODUCT_HANDLE_PATTERN, PRODUCT_SEARCH_HINT, product_handle

logger = get_logger(__name__)

# The store is asked for the product's title before the message goes on: a slow
# one must not hold the message up, and its handle still says which product
STORE_TIMEOUT_SECONDS = 2.0
# What the store may say of the product, with the longest text kept of each
STORE_TEXTS = {'title': 200, 'note': 100, 'answers': 1500}
# What the prompt calls each
STORE_LABELS = {'title': 'Title', 'note': 'Note', 'answers': "The store's own answers"}
# For the prompt alone, not kept with the message
PROMPT_ONLY = frozenset({'answers'})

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


async def named_about(session: dict, value: Any) -> Optional[dict]:
    """What the message is about, checked, with the product's title and note from the
    store itself when they can be read in time. Never from the visitor's browser."""
    about = clean_about(value)
    if not about or about['kind'] != PRODUCT:
        return about
    try:
        product = await asyncio.wait_for(
            asyncio.to_thread(reply_ui.about_product, str(session.get('agent_id')), str(session.get('org_id')),
                              about['handle'], str(session.get('session_id'))),
            STORE_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning("The store took too long to name the product a message is about")
        return about
    texts = {key: str(product[key])[:longest] for key, longest in STORE_TEXTS.items() if product.get(key)}
    return {**about, **texts}


def set_about(session: dict, about: Optional[dict]) -> None:
    """Keep what this message is about (named_about) for its turn; an earlier
    message's never lingers."""
    if about:
        session[ABOUT_SESSION_KEY] = about
    else:
        session.pop(ABOUT_SESSION_KEY, None)


def products_in_view(session: dict) -> List[str]:
    """The handles of the products the visitor's page and message are about."""
    page = session.get(PAGE_SESSION_KEY) or {}
    about = session.get(ABOUT_SESSION_KEY) or {}
    return [handle for handle in (product_handle(page.get('url')), about.get('handle')) if handle]


def about_attributes(session: dict) -> dict:
    """The part of the visitor's stored message that says what it is about."""
    about = session.get(ABOUT_SESSION_KEY)
    if not about:
        return {}
    return {ABOUT_ATTRIBUTE: {key: value for key, value in about.items() if key not in PROMPT_ONLY}}


def about_context(about: Optional[dict]) -> Optional[str]:
    """Prompt text telling the agent what the visitor's message is about."""
    if not about:
        return None
    if about['kind'] == STORE:
        return ("The customer's message is about the store in general, not about one product "
                "or the page they are on.")
    lines = [f"{label}: {about[key]}" for key, label in STORE_LABELS.items() if about.get(key)]
    lines.append(f"Product handle: {about['handle']}")
    return ("The customer picked one of the store's products in the chat, and their message is about it. "
            "When they ask about \"this\" or \"it\" without naming anything, they mean this product, "
            "not the page they are on.\n"
            + visitor_data_block(ABOUT_LABEL, "\n".join(lines))
            + f"\n{PRODUCT_SEARCH_HINT}")
