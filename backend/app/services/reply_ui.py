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
from typing import Any, Dict, Iterable, List, Optional, Protocol, Tuple

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.agent import Agent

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

# A layer's window on a phone: from the bottom of the screen, not all of it
PHONE_SHEET = 'sheet'

# The reply's own keys, live and stored: a layer never writes these
CORE_KEYS = frozenset({
    'message', 'type', 'session_id', 'message_id', 'quick_replies', 'handover', 'sources',
    'shopify_output', 'form_data', 'prompt_message', 'confirmation_message', 'request_rating',
    'visitor_feedback', 'about', 'transfer_to_human', 'transfer_reason', 'transfer_description',
    'end_chat', 'end_chat_reason', 'end_chat_description',
})


class TurnEvents:
    """What one turn's tools did, in order. Given to the toolkits for a chat
    that can show more than text (the widget panel), read once the reply is
    ready."""

    def __init__(self, languages: Optional[List[str]] = None, products_in_view: Optional[List[str]] = None) -> None:
        # The visitor's preferred languages, most preferred first (visitor_language.py)
        self.languages: List[str] = list(languages or [])
        # The handles of the store products they are looking at or asking about
        self.products_in_view: List[str] = list(products_in_view or [])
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


class SuggestionRules(Protocol):
    """The store's own say in which of its products the assistant suggests."""

    def choose(self, found: List[Dict[str, Any]], limit: int, query: str,
               in_view: Iterable[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """(up to `limit` to suggest, the ones never to), of the products a tool found for
        `query`, in the order found. The first one found that may be suggested always is.
        `in_view` are the handles of those the visitor has in front of them."""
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

    def page_data(self, db: Session, agent: Agent) -> Dict[str, Any]:
        """Optional. What the layer's side of the widget starts with, before anyone
        connects. JSON values only, and only what any visitor of the site may read."""
        ...

    def window_size(self, db: Session, agent: Agent) -> Optional[Dict[str, Any]]:
        """Optional. The corner window's size while the layer opens the chat:
        {width, height} in pixels. A size the site or the dashboard set wins. With
        `phone: 'sheet'` a phone shows it from the bottom of the screen, as tall as it is."""
        ...

    def about_product(self, agent_id: str, org_id: str, handle: str, session_id: str) -> Optional[Dict[str, str]]:
        """Optional. {title, note} of a product of the agent's store, when shoppers
        can see it; `note` is what the store says of it, if anything. Asked once for
        each message about a product, in this conversation. Blocking: called off the
        event loop."""
        ...

    def suggestion_rules(self, agent_id: str, org_id: str) -> Optional[SuggestionRules]:
        """Optional. The store's rules for what the assistant suggests, or None."""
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


def page_data(db: Session, agent: Agent) -> Optional[Dict[str, Any]]:
    """What the active layer gives the widget to start with; None without one, or
    when it fails (the widget then opens as it does without the layer)."""
    read = getattr(_active(), 'page_data', None)
    if read is None:
        return None
    try:
        # A savepoint: a failed query must not end the request's own transaction
        with db.begin_nested():
            data = read(db, agent)
        return json.loads(json.dumps(data)) if data else None
    except Exception as e:
        logger.error(f"Chat UI layer failed to give the widget its data: {e}")
        return None


def window_size(db: Session, agent: Agent) -> Optional[Dict[str, Any]]:
    """The size the active layer opens the corner window at; None for the usual one."""
    read = getattr(_active(), 'window_size', None)
    if read is None:
        return None
    try:
        with db.begin_nested():
            size = read(db, agent)
        if not size:
            return None
        phone = {'phone': PHONE_SHEET} if size.get('phone') == PHONE_SHEET else {}
        return {**{side: int(size[side]) for side in ('width', 'height')}, **phone}
    except Exception as e:
        logger.error(f"Chat UI layer failed to give its window size: {e}")
        return None


def about_product(agent_id: str, org_id: str, handle: str, session_id: str) -> Dict[str, str]:
    """The {title, note} of the store product a message is about; {} when nobody can say."""
    read = getattr(_active(), 'about_product', None)
    if read is None:
        return {}
    try:
        return read(agent_id, org_id, handle, session_id) or {}
    except Exception as e:
        logger.error(f"Chat UI layer failed to name a product: {e}")
        return {}


def suggestion_rules(agent_id: str, org_id: str) -> Optional[SuggestionRules]:
    """The store's rules for what the assistant suggests; None for what a search finds."""
    read = getattr(_active(), 'suggestion_rules', None)
    if read is None:
        return None
    try:
        return read(agent_id, org_id)
    except Exception as e:
        logger.error(f"Chat UI layer failed to give the store's suggestion rules: {e}")
        return None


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
