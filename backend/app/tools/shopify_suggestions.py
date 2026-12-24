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

Which of the products a Shopify search found the assistant suggests, and in what
order: a chat UI layer may have the store's own say in it (reply_ui.suggestion_rules).
Without one, that is what the search found.
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.services.reply_ui import SuggestionRules

# Read beside the ones asked for while there are rules, to fill the places of those left out
SPARE_PRODUCTS = 12
# The most Shopify gives in one page
SHOPIFY_PAGE_MAX = 250


@dataclass(frozen=True)
class Suggested:
    products: List[Dict[str, Any]]
    page_info: Dict[str, Any] = field(default_factory=dict)
    # Some matched, but the store doesn't want them suggested
    held_back: bool = False


def products_to_read(limit: int, rules: Optional[SuggestionRules]) -> int:
    return limit if rules is None else max(limit, min(limit + SPARE_PRODUCTS, SHOPIFY_PAGE_MAX))


def suggested(products: List[Dict[str, Any]], limit: int, rules: Optional[SuggestionRules], *,
              query: str = "", in_view: Iterable[str] = ()) -> Suggested:
    """What to suggest of products read without cursors (one page is all there is)."""
    if rules is None:
        return Suggested(products)
    page, left_out = rules.choose(products, limit, query, in_view)
    return Suggested(page, held_back=bool(left_out))


def suggested_page(connection: Dict[str, Any], to_product: Callable[[Dict[str, Any]], Dict[str, Any]], limit: int,
                   rules: Optional[SuggestionRules], *, query: str = "", in_view: Iterable[str] = (),
                   skip: Optional[str] = None) -> Suggested:
    """What to suggest of a page of Shopify's products (`edges` with their cursors, and
    `pageInfo`), without the product `skip`."""
    edges = connection.get("edges") or []
    page_info = connection.get("pageInfo") or {}
    products = [to_product(edge.get("node") or {}) for edge in edges]
    found = [product for product in products if product["id"] != skip]
    if rules is None:
        return Suggested(found[:limit], page_info)
    page, left_out = rules.choose(found, limit, query, in_view)
    settled = {product["id"] for product in (*page, *left_out)} | {skip}
    waiting = next((at for at, product in enumerate(products) if product["id"] not in settled), None)
    if waiting:
        # The next page starts at the first one there was no room for
        page_info = {**page_info, "hasNextPage": True, "endCursor": edges[waiting - 1].get("cursor")}
    return Suggested(page, page_info, bool(left_out))
