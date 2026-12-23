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

The seam between a reply and the chat UI layer that draws more than its text.

Tools record what happened in a turn as neutral events (an order was looked up,
the visitor was asked to confirm their email). A chat UI layer turns them into
what the widget shows next to the reply, under payload keys it declares; the
same keys are stored with the reply and restored with it (visitor_payload.py).
Without one (a self-hosted build), the reply's text is the whole answer, so a
tool's own answer must always say what matters in words.

Nothing here may break a reply: a layer that fails is logged and the reply goes
out as text.
"""

import importlib
import json
from typing import Any, Dict, List, Optional, Protocol, Tuple

from sqlalchemy.orm import Session

from app.core.logger import get_logger

logger = get_logger(__name__)

# What tools record, with the data each carries
ORDER_EVENT = 'order'                    # {'order': <the Shopify order record, as ShopifyService.get_order returns it>}
RECENT_ORDERS_EVENT = 'recent_orders'    # {'orders': [<order summaries>]}
TICKET_EVENT = 'ticket'                  # {'number': 'TKT-12', 'status': 'open'}
EMAIL_CHECK_EVENT = 'email_check'        # {}: the visitor is asked to prove their email

# The payload key of the pictures and videos an answer shows from its pages
# (stored with the page's knowledge, rich_media.py)
MEDIA_KEY = 'media'

# The module that installs a chat UI layer, when the build has one
LAYER_MODULE = 'app.enterprise.chat_ui'

# The reply's own keys, live and stored: a layer never writes these
CORE_KEYS = frozenset({
    'message', 'type', 'session_id', 'message_id', 'quick_replies', 'handover', 'sources',
    'shopify_output', 'form_data', 'prompt_message', 'confirmation_message', 'request_rating',
    'visitor_feedback', 'transfer_to_human', 'transfer_reason', 'transfer_description',
    'end_chat', 'end_chat_reason', 'end_chat_description',
})


class TurnEvents:
    """What one turn's tools did, in order. Given to the toolkits for a chat
    that can show more than text (the widget panel), read once the reply is
    ready."""

    def __init__(self, languages: Optional[List[str]] = None) -> None:
        # The visitor's preferred languages, most preferred first (visitor_language.py)
        self.languages: List[str] = list(languages or [])
        self._events: List[Tuple[str, Dict[str, Any]]] = []

    def add(self, kind: str, data: Optional[Dict[str, Any]] = None) -> None:
        self._events.append((kind, dict(data or {})))

    def of(self, kind: str) -> List[Dict[str, Any]]:
        return [data for event_kind, data in self._events if event_kind == kind]

    def all(self) -> List[Tuple[str, Dict[str, Any]]]:
        return list(self._events)

    def reset(self) -> None:
        """Before a retry: the failed attempt's events are not this turn's."""
        self._events = []


class PageMediaPicker(Protocol):
    """Lets one turn's answer show pictures and videos from the pages it was
    written from. The model only ever picks from what it was offered: an address
    it writes itself is never shown."""

    # Said once in the agent's instructions
    instructions: str

    def offer(self, media: List[Dict[str, str]]) -> str:
        """What the model reads beside a page it found, for that page's media
        (rich_media.page_media), or ''."""
        ...

    def take(self, message: str) -> Tuple[str, List[Dict[str, str]]]:
        """The answer without the model's picks, and what to show under it."""
        ...

    def reset(self) -> None:
        """A new attempt: what the last one was offered no longer counts."""
        ...


class UILayer(Protocol):
    # The payload keys the layer writes: the only ones taken from reply_extras,
    # and the ones a restored message gives back to the widget
    payload_keys: frozenset

    def reply_extras(self, events: TurnEvents) -> Dict[str, Any]:
        """What the widget shows with this reply, by payload key. JSON values only:
        stored with the reply too, so a reload shows the same."""
        ...

    def add_shopify_tools(self, toolkit: Any) -> None:
        """Tools the layer adds to the Shopify toolkit for a chat it draws."""
        ...

    def media_picker(self, db: Session, organization_id: Any, agent_id: Any) -> Optional[PageMediaPicker]:
        """For an agent whose answers show media from their pages, else None."""
        ...


_layer: Optional[UILayer] = None


def install(layer: Optional[UILayer]) -> None:
    global _layer
    _layer = layer


def _active() -> Optional[UILayer]:
    return _layer


def installed() -> bool:
    """Whether replies can show more than text (cards, the product carousel)."""
    return _layer is not None


def payload_keys() -> frozenset:
    """The keys the active layer writes on a reply (never a core key)."""
    layer = _active()
    return frozenset(getattr(layer, 'payload_keys', ()) or ()) - CORE_KEYS if layer is not None else frozenset()


def reply_extras(events: Optional[TurnEvents]) -> Dict[str, Any]:
    """What the layer draws for this turn: its own keys only, with values, as JSON."""
    layer = _active()
    if layer is None or events is None:
        return {}
    try:
        allowed = payload_keys()
        extras = {key: value for key, value in dict(layer.reply_extras(events) or {}).items()
                  if key in allowed and value}
        # A value that can't be stored would lose the whole reply
        return json.loads(json.dumps(extras))
    except Exception as e:
        logger.error(f"Chat UI layer failed on a reply; sending it as text: {e}")
        return {}


def add_shopify_tools(toolkit: Any) -> None:
    layer = _active()
    if layer is None:
        return
    try:
        layer.add_shopify_tools(toolkit)
    except Exception as e:
        logger.error(f"Chat UI layer failed to add its Shopify tools: {e}")


def media_picker(db: Session, organization_id: Any, agent_id: Any) -> Optional[PageMediaPicker]:
    layer = _active()
    if layer is None:
        return None
    try:
        return layer.media_picker(db, organization_id, agent_id)
    except Exception as e:
        logger.error(f"Chat UI layer failed to prepare page media: {e}")
        return None


def offer_media(picker: Optional[PageMediaPicker], media: Any) -> str:
    """The line beside a found page about its pictures and videos, or ''."""
    if picker is None or not isinstance(media, list) or not media:
        return ''
    try:
        return picker.offer(media)
    except Exception as e:
        logger.error(f"Page media not offered: {e}")
        return ''


def take_media(picker: Optional[PageMediaPicker], message: Any) -> Tuple[Any, List[Dict[str, str]]]:
    """The answer's text and the pictures and videos to show under it."""
    if picker is None or not isinstance(message, str):
        return message, []
    try:
        text, media = picker.take(message)
        return text, media
    except Exception as e:
        logger.error(f"Page media not taken from a reply: {e}")
        return message, []


def load() -> bool:
    """Install the build's chat UI layer, if it has one. Whether one was installed."""
    try:
        module = importlib.import_module(LAYER_MODULE)
    except ModuleNotFoundError as e:
        # Only the layer's own absence is quiet; a broken import inside it is not
        if e.name and (e.name == LAYER_MODULE or LAYER_MODULE.startswith(e.name + '.')):
            return False
        logger.error(f"Chat UI layer failed to import: {e}")
        return False
    except Exception as e:
        logger.error(f"Chat UI layer failed to import: {e}")
        return False
    try:
        module.register()
    except Exception as e:
        logger.error(f"Chat UI layer failed to register: {e}")
        return False
    return _layer is not None
