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
"""

import random
import re
import time
from html import escape

import pytest
from bs4 import BeautifulSoup

from app.services.help_center_content import (
    excerpt,
    read_time_label,
    read_time_minutes,
    render_article_html,
    to_plain_text,
)

RICH = """## Getting started

From the dashboard, open [Settings](https://app.example.com/settings) and pick a connector.

1. Click **Add source**.
2. Authenticate.

![shot](https://cdn.example.com/a.png)

> Tip: assign roles as you invite.
"""


def test_render_produces_expected_tags():
    html = render_article_html(RICH)
    assert "<h2>" in html
    assert "<ol>" in html and "<li>" in html
    assert '<img alt="shot" src="https://cdn.example.com/a.png">' in html
    assert "<blockquote>" in html
    assert '<a href="https://app.example.com/settings"' in html


def test_render_sanitizes_scripts_and_bad_urls():
    html = render_article_html(
        '<script>alert(1)</script>\n\n[bad](javascript:alert(1))\n\n<img src=x onerror=alert(1)>'
    )
    assert "<script" not in html
    assert "javascript:" not in html
    assert "onerror" not in html


def test_render_rewrites_link_rel():
    html = render_article_html("[docs](https://docs.example.com)")
    assert 'rel="noopener noreferrer nofollow"' in html


def test_base_path_prefixes_internal_links_only():
    """Root-relative intra-help-center links (/a/{slug}, /) get the serving prefix;
    images and external links do not — so links work under path mode AND a custom
    domain from the SAME stored content."""
    md = "[other](/a/x) [home](/) ![i](/api/v1/uploads/y.png) [ext](https://e.com)"
    # Path mode: prefix added.
    html = render_article_html(md, base_path="/help/acme")
    assert 'href="/help/acme/a/x"' in html
    assert 'href="/help/acme/"' in html
    assert 'src="/api/v1/uploads/y.png"' in html          # image NOT prefixed
    assert 'href="https://e.com"' in html                 # external NOT prefixed
    # Host/custom-domain mode (base_path=""): stored links serve as-is at root.
    root = render_article_html(md)
    assert 'href="/a/x"' in root and 'href="/help/' not in root


def test_link_paths_resolve_cross_links_to_preserved_paths():
    """Bodies STORE /a/{slug} so links survive a path edit; the article's real
    served path is substituted at render time, avoiding a 301 hop."""
    md = "[moved](/a/x) [stayed](/a/y) [home](/)"
    link_paths = {"x": "/hc/en-us/articles/1"}

    html = render_article_html(md, link_paths=link_paths)
    assert 'href="/hc/en-us/articles/1"' in html
    assert 'href="/a/y"' in html          # no preserved path — unchanged
    assert 'href="/"' in html

    # The serving prefix still applies on top, in path mode.
    prefixed = render_article_html(md, base_path="/help/acme", link_paths=link_paths)
    assert 'href="/help/acme/hc/en-us/articles/1"' in prefixed
    assert 'href="/help/acme/a/y"' in prefixed


def test_to_plain_text_strips_markdown_and_html():
    plain = to_plain_text(RICH)
    assert "##" not in plain and "**" not in plain
    assert "<" not in plain and ">" not in plain
    assert "Getting started" in plain and "Add source" in plain


def test_excerpt_truncates_on_word_boundary():
    long = "word " * 60
    out = excerpt(long, length=40)
    assert len(out) <= 41 and out.endswith("…")
    assert " word" not in out[-2:]  # cut cleanly, not mid-word


def test_read_time_is_at_least_one_minute():
    assert read_time_minutes("short") == 1
    assert read_time_label("short") == "1 min read"
    assert read_time_minutes("word " * 800) >= 3


_HOSTILE = [
    "*[", "[", "]", "](", "]: ", "(", ")", "!", "''", '""', "\\", "`", "```\n", "~~~\n", "\n", "\n\n", "\r", "    ", "- ", "1. ", "> ", "# ",
    "| a |\n", "|---|\n", "**", "_", ":   ", "x", "[^1]", "[^1]: ", "*[x]: ", "{: onclick=x }", "{", "}", "<", ">", "&lt;", "&#106;",
    "<script>", "</script>", "<img src=x onerror=x>", "<svg onload=x>", "<div markdown=1>", "</div>", "<!--", "-->", "<?", "<![CDATA[",
    "<a href='javascript:x'>", "javascript:x", "java\tscript:x", "data:text/html,x", "https://ok.example", "\x02", "\x03",
]


def _nested_list(levels: int) -> str:
    return "\n".join("    " * depth + "- x" for depth in range(levels))


@pytest.mark.parametrize("tangle", [
    "[" * 20_000, "![" * 10_000, "[a](" * 5_000, "`" * 20_000,
    "".join("`" * n + "a" for n in range(1, 200)), "- " * 10_000 + "x",
    ">" * 51 + "x", "> " * 51 + "x", "1. " * 51 + "x", "> - " * 26 + "x", "*[x]: ''", '*[x] : ""', "- *[x]:  ''",
    "> *[x]:\n> ''", "a\n*[x\ny]: ''", "-     " * 51 + "x",
    _nested_list(51), "\n".join("\t" * depth + "* x" for depth in range(51)),
    "*\x02[x]: ''",
])
def test_text_the_parser_would_choke_on_is_shown_as_typed(tangle):
    started = time.monotonic()
    typed = escape(tangle.replace("\x02", ""), quote=False).replace("\n", "<br>\n")
    assert render_article_html(tangle + "\n<script>") == f"<p>{typed}<br>\n&lt;script&gt;</p>"
    assert to_plain_text(tangle) == " ".join(tangle.replace("\x02", "").split())
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("tangle", ["*[x]: ''\ny", _nested_list(51)])
@pytest.mark.parametrize("new_line", ["\r", "\r\n"])
def test_other_line_endings_are_no_way_around_that(tangle, new_line):
    assert render_article_html(tangle.replace("\n", new_line)) == render_article_html(tangle)
    assert "<br>" in render_article_html(tangle)


def test_no_mix_of_markup_breaks_the_parser_or_gets_a_script_through():
    """Runs on whichever version of the parser is installed."""
    pieces = random.Random(1)
    for _ in range(1500):
        text = "".join(pieces.choices(_HOSTILE, k=pieces.randint(2, 25)))
        page = BeautifulSoup(render_article_html(text), "html.parser")
        assert not page.find(["script", "svg", "style", "object", "form"]), text
        for element in page.find_all(True):
            assert not any(name.startswith("on") for name in element.attrs), text
            assert not re.match(r"\s*(javascript|data|vbscript):", element.get("href") or element.get("src") or "", re.I), text


@pytest.mark.parametrize("text, tag, times", [
    (">" * 50 + "x", "<blockquote>", 50), (_nested_list(50), "<ul>", 50), ("- " * 200, "<hr>", 1), ("* " * 200, "<hr>", 1),
    ("```\n" + " " * 400 + "x\n```", "<code>", 1), ("*[x]: Name\n\nx", "<p>x</p>", 1), ("**x**\n\n[x]: ''", "<strong>", 1),
])
def test_what_is_not_too_deep_is_still_markdown(text, tag, times):
    assert render_article_html(text).count(tag) == times


def test_many_brackets_and_code_that_close_are_still_markdown():
    text = "[a](https://example.com) `b` " * 200 + "\n\n[ ] one [ \n\n" * 100
    html = render_article_html(text)
    assert html.count("<a ") == html.count("<code>") == 200
