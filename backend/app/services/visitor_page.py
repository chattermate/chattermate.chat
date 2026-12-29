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

The page the visitor is looking at while they chat, sent by the widget with
each message, so "is this in stock?" can be answered about the product on the
page. The page comes from the visitor's browser: it is data for the agent's
instructions, fenced as untrusted, never instructions itself.
"""

import re
from typing import Any, Optional
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from app.agents.guardrail_policy import visitor_data_block
from app.utils.letters import COMBINING_MARKS
from app.utils.sanitize import sanitize_message
from app.utils.secret_redaction import redact_secrets

PAGE_URL_MAX = 500
PAGE_TITLE_MAX = 200
# The socket session key the widget's current page is kept under for this turn
PAGE_SESSION_KEY = 'page'
PAGE_LABEL = "CURRENT PAGE"
# The product page (its handle) the visitor's last message in this socket session came from
_LAST_PRODUCT_PAGE_KEY = 'last_product_page'

# A store product's handle, as its page's address spells it
PRODUCT_HANDLE_PATTERN = rf'[\w{COMBINING_MARKS}-]{{1,255}}'
# Follows the fenced handle: how to find that product
PRODUCT_SEARCH_HINT = ("With a product search tool, search for handle: followed by the product handle above "
                       "to find this product.")

# A store product page: /products/<handle>, optionally under a locale
# (/en-gb/...) or a collection (/collections/<c>/products/<handle>)
_PRODUCT_PATH = re.compile(
    r'^(?:/[a-z]{2}(?:-[a-z]{2})?)?(?:/collections/[^/]+)?/products/(' + PRODUCT_HANDLE_PATTERN + r')/?$', re.I)
_BAD_URL_CHARS = re.compile(r'[\s<>]')
# Characters a browser can leave unencoded in a URL (men's-guide): encoded, not refused
_ENCODE_SAFE = "/?&=%:+,;@!$*()[]~-._"


def _clean_url(value: Any) -> Optional[str]:
    """An http(s) URL without its fragment, at most PAGE_URL_MAX long (the
    query goes first when it is too long); None for anything else."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > 4 * PAGE_URL_MAX or _BAD_URL_CHARS.search(value):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port  # raises on an out-of-range port
    except ValueError:
        return None
    if parts.scheme.lower() not in ('http', 'https') or not parts.hostname:
        return None
    # Host and port only: login details (user:pass@) never reach the model
    host = f'[{parts.hostname}]' if ':' in parts.hostname else parts.hostname
    netloc = f'{host}:{port}' if port else host
    scheme = parts.scheme.lower()
    path, query = quote(parts.path, safe=_ENCODE_SAFE), quote(parts.query, safe=_ENCODE_SAFE)
    url = urlunsplit((scheme, netloc, path, query, ''))
    if len(url) > PAGE_URL_MAX:
        url = urlunsplit((scheme, netloc, path, '', ''))
    if len(url) > PAGE_URL_MAX:
        return None
    url, _ = redact_secrets(url)
    return url


def _clean_title(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = " ".join(sanitize_message(value).split())[:PAGE_TITLE_MAX].strip()
    text, _ = redact_secrets(text)
    return text or None


def clean_page(value: Any) -> Optional[dict]:
    """The widget's {url, title}, validated; None unless it has an http(s) URL."""
    if not isinstance(value, dict):
        return None
    url = _clean_url(value.get('url'))
    if not url:
        return None
    return {'url': url, 'title': _clean_title(value.get('title'))}


def product_handle(url: Optional[str]) -> Optional[str]:
    """The product handle when the URL is a store product page."""
    if not url:
        return None
    match = _PRODUCT_PATH.match(unquote(urlsplit(url).path))
    return match.group(1).lower() if match else None


def product_page_arrived_at(session: dict) -> Optional[dict]:
    """The product page this message comes from, when the visitor's last one didn't.
    Called once for each message: it remembers where this one came from."""
    page = session.get(PAGE_SESSION_KEY) or {}
    handle = product_handle(page.get('url'))
    before = session.get(_LAST_PRODUCT_PAGE_KEY)
    session[_LAST_PRODUCT_PAGE_KEY] = handle
    return {'handle': handle, 'title': page.get('title')} if handle and handle != before else None


def page_context(page: Optional[dict], this_is_the_page: bool = True) -> Optional[str]:
    """Prompt text telling the agent which page the visitor is viewing.
    `this_is_the_page` is False when the message says what it is about
    (message_about.py): the page is then only where the visitor is."""
    if not isinstance(page, dict) or not page.get('url'):
        return None
    lines = [f"Title: {page['title']}"] if page.get('title') else []
    lines.append(f"URL: {page['url']}")
    # The handle is the visitor's text too: it stays in the fence, and only the
    # fixed hint about using it goes outside
    handle = product_handle(page['url'])
    if handle:
        lines.append(f"Product handle: {handle}")
    text = "The customer is viewing this page of the website while they chat."
    if this_is_the_page:
        text += (" When they ask about \"this\" or \"it\" without naming anything, "
                 "they mean what this page shows.")
    text += "\n" + visitor_data_block(PAGE_LABEL, "\n".join(lines))
    if handle and this_is_the_page:
        text += f"\nThe page is one of the store's product pages. {PRODUCT_SEARCH_HINT}"
    return text
