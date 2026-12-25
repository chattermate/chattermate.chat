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

A site whose pages are linked only from its menu is learned in full. The menu
is not content, so it is stripped from what a page says, and its links used to
go with it: such a site was learned as one page, its home page.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from app.knowledge import enhanced_website_reader
from app.knowledge.crawl_scope import DEFAULT_CRAWL_SCOPE, CrawlScope
from app.knowledge.enhanced_website_reader import EnhancedWebsiteReader

SITE = "https://site.example"
TEXT = "We repair bikes of every kind in our workshop, six days a week, with a one year guarantee."

NAV = '<nav><a href="/prices">Prices</a><a href="/contact">Contact</a></nav>'
MENU_CLASS = '<div class="mobile-menu"><a href="/prices">Prices</a><a href="/contact">Contact</a></div>'
SIDEBAR = '<div class="sidebar"><a href="/prices">Prices</a><a href="/contact">Contact</a></div>'


def _page(menu: str = "", body: str = TEXT) -> str:
    return f"<html><head><title>Bikes</title></head><body>{menu}<main><p>{body}</p></main></body></html>"


@pytest.fixture
def site(monkeypatch):
    """Serve pages by address, and optionally what the browser fallback returns."""
    pages, browser = {}, MagicMock(is_available=False)

    def fetch(_client, url):
        page = pages[url]
        if isinstance(page, Exception):
            raise page
        return SimpleNamespace(text=page, url=url)

    monkeypatch.setattr(enhanced_website_reader, "fetch_page", fetch)
    monkeypatch.setattr(enhanced_website_reader, "crawler_http_client", MagicMock())
    monkeypatch.setattr(enhanced_website_reader, "get_crawl4ai_fallback", lambda **_: browser)
    monkeypatch.setattr(enhanced_website_reader.time, "sleep", lambda _: None)
    monkeypatch.setattr(EnhancedWebsiteReader, "delay", lambda self: None)
    return SimpleNamespace(pages=pages, browser=browser)


def _reader(**options) -> EnhancedWebsiteReader:
    return EnhancedWebsiteReader(**{"max_depth": 3, "max_links": 10, "min_content_length": 50, **options})


def _read(reader: EnhancedWebsiteReader, depth: int = 1):
    return reader._process_url((SITE, depth), CrawlScope.for_seed(SITE, DEFAULT_CRAWL_SCOPE))


@pytest.mark.parametrize("menu", [NAV, MENU_CLASS, SIDEBAR])
def test_links_only_in_the_menu_are_followed(site, menu):
    site.pages[SITE] = _page(menu)
    _, content, links = _read(_reader())
    assert links == [(f"{SITE}/prices", 2), (f"{SITE}/contact", 2)]
    # The menu itself still isn't learned as text
    assert TEXT in content and "Prices" not in content


def test_the_whole_site_is_learned_from_its_menu(site):
    site.pages.update({SITE: _page(NAV), f"{SITE}/prices": _page(NAV, "A service costs forty pounds. " * 3),
                       f"{SITE}/contact": _page(NAV, "Find us behind the station, on Mill Lane. " * 3)})
    assert set(_reader(max_workers=1).crawl(SITE)) == set(site.pages)


def test_no_links_are_followed_at_the_deepest_level(site):
    site.pages[SITE] = _page(NAV)
    _, _, links = _read(_reader(max_depth=1))
    assert links == []


def test_links_in_a_menu_the_browser_drew_are_followed(site):
    """A page too thin as served, whose text and menu only exist once rendered."""
    site.pages[SITE] = _page(body="Loading")
    site.browser.is_available = True
    site.browser.fetch_with_browser.return_value = (None, BeautifulSoup(_page(NAV), "html.parser"), None)
    _, content, links = _read(_reader())
    assert TEXT in content
    assert links == [(f"{SITE}/prices", 2), (f"{SITE}/contact", 2)]


def test_links_are_followed_when_only_the_browser_can_open_the_page(site):
    site.pages[SITE] = RuntimeError("refused")
    site.browser.is_available = True
    site.browser.fetch_with_browser.return_value = (None, BeautifulSoup(_page(NAV), "html.parser"), None)
    _, _, links = _read(_reader())
    assert links == [(f"{SITE}/prices", 2), (f"{SITE}/contact", 2)]


def test_the_served_menu_is_kept_when_the_browser_returns_only_text(site):
    site.pages[SITE] = _page(NAV, "Loading")
    site.browser.is_available = True
    site.browser.fetch_with_browser.return_value = (TEXT, None, None)
    _, content, links = _read(_reader())
    assert content == TEXT
    assert links == [(f"{SITE}/prices", 2), (f"{SITE}/contact", 2)]


def test_a_malformed_link_costs_neither_the_page_nor_its_other_links(site):
    site.pages[SITE] = _page('<nav><a href="http://[your-site]/x">Template</a><a href="/prices">Prices</a></nav>')
    _, content, links = _read(_reader())
    assert TEXT in content
    assert links == [(f"{SITE}/prices", 2)]
