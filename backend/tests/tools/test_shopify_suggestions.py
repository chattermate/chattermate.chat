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
What the assistant suggests of a page of Shopify's products, with and without the
store's own say (reply_ui.suggestion_rules).
"""

import pytest

from app.tools.shopify_suggestions import SHOPIFY_PAGE_MAX, SPARE_PRODUCTS, products_to_read, suggested, suggested_page


class Rules:
    """Leaves some out and shows the rest in order."""

    def __init__(self, *never):
        self.never, self.asked = never, []

    def choose(self, found, limit, query, in_view):
        self.asked.append((limit, query, list(in_view)))
        kept = [one for one in found if one["id"] not in self.never]
        return kept[:limit], [one for one in found if one["id"] in self.never]


def page(*ids, more=False):
    return {"edges": [{"cursor": f"c{one}", "node": {"id": one}} for one in ids], "pageInfo": {"hasNextPage": more, "endCursor": f"c{ids[-1]}"}}


def ids(result):
    return [one["id"] for one in result.products]


def test_reads_spare_ones_only_while_there_are_rules():
    assert products_to_read(8, None) == 8
    assert products_to_read(8, Rules()) == 8 + SPARE_PRODUCTS
    assert products_to_read(SHOPIFY_PAGE_MAX - 1, Rules()) == SHOPIFY_PAGE_MAX


def test_without_rules_it_is_what_shopify_found():
    found = suggested_page(page(1, 2, 3, more=True), dict, 3, None)
    assert (ids(found), found.page_info, found.held_back) == ([1, 2, 3], {"hasNextPage": True, "endCursor": "c3"}, False)


@pytest.mark.parametrize("never, shown, cursor", [([], [1, 2], "c2"), ([1], [2, 3], "c3"), ([2], [1, 3], "c3"), ([1, 2, 3], [4, 5], "c5")])
def test_the_next_page_starts_at_the_first_there_was_no_room_for(never, shown, cursor):
    found = suggested_page(page(1, 2, 3, 4, 5, 6), dict, 2, Rules(*never))
    assert (ids(found), found.page_info) == (shown, {"hasNextPage": True, "endCursor": cursor})


def test_a_page_with_room_for_all_ends_where_shopifys_does():
    found = suggested_page(page(1, 2, 3), dict, 3, Rules(3))
    assert (found.page_info["hasNextPage"], found.held_back) == (False, True)


def test_the_product_the_others_are_like_is_not_one_of_them():
    for rules in (None, Rules()):
        found = suggested_page(page(1, 2, 3), dict, 2, rules, skip=1)
        assert (ids(found), found.held_back, found.page_info["hasNextPage"]) == ([2, 3], False, False)


def test_what_was_asked_and_is_in_view_reaches_the_rules():
    rules = Rules()
    suggested_page(page(1), dict, 2, rules, query="mug", in_view=["cup"])
    suggested([{"id": 1}], 5, rules)
    assert rules.asked == [(2, "mug", ["cup"]), (5, "", [])]


@pytest.mark.parametrize("connection", [{}, {"edges": None, "pageInfo": None}])
def test_nothing_found(connection):
    found = suggested_page(connection, dict, 2, Rules())
    assert (found.products, found.page_info, found.held_back) == ([], {}, False)
