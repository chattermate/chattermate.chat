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

FAQ answers are authored and stored as Markdown so a single Text column can hold
rich help-center articles (headings, images, links, ordered steps, callouts).
This module turns that Markdown into HTML for the public page, and into plain
text for previews, meta descriptions and FAQPage structured data.

Security: the rendered HTML is dropped onto the *public* help center, so an org
admin's Markdown is untrusted input for visitors. Everything is run through an
nh3 (ammonia) allowlist clean — the template must mark this output `| safe`, so
this is the ONLY place org content is ever trusted as HTML. An installed
extension's embeds (rich_media.py) are the one thing added after the clean, built
by it from parsed parts, never from the author's markup.
"""

import re
from html import escape
from typing import Iterable, Mapping, Optional

import markdown as _markdown
import nh3
from bs4 import BeautifulSoup
from markdown.extensions import Extension

from app.services import rich_media

# `extra` enables tables/fenced code/etc; `sane_lists` fixes mixed list quirks;
# `nl2br` treats single newlines as <br> so plain-text FAQ answers (the common
# case) keep their line breaks without the author needing blank lines.
_MD_EXTENSIONS = ["extra", "sane_lists", "nl2br"]

# Allowlist of tags a help-center article may contain. Anything else (script,
# style, iframe, form, event handlers, …) is stripped by nh3.
_ALLOWED_TAGS = {
    "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
    "strong", "b", "em", "i", "u", "s", "del", "code", "pre", "blockquote",
    "ul", "ol", "li", "a", "img",
    "table", "thead", "tbody", "tr", "th", "td",
    "figure", "figcaption", "span",
}
_ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
}
# Block javascript:/data: URLs; images and links may only point at real hosts.
_URL_SCHEMES = {"http", "https", "mailto"}

_WHITESPACE_RE = re.compile(r"\s+")

# The Markdown parser looks for the end of each open bracket and backtick run
# through the rest of its paragraph. Past these, in one paragraph, that takes it
# seconds to minutes, and no real text comes close.
_MAX_OPEN_BRACKETS = 50
_MAX_BACKTICK_RUN = 20
_BACKTICK_RUN_RE = re.compile("`{%d}" % (_MAX_BACKTICK_RUN + 1))
_PARAGRAPH_END_RE = re.compile(r"\n[ \t]*\n")
_BRACKET_PAIRS = ("[]", "()")
# What the parser drops, and what it reads as a new line, before it starts
_DROPPED_RE = re.compile("[\x02\x03]")
_NEW_LINE_RE = re.compile(r"\r\n?")
# Quotes and lists inside one another. The parser goes a call deeper for each, and
# how many it survives differs between its versions, so it never gets to choose.
_MAX_NESTING = 50
_INDENT_PER_LEVEL = 4
_NESTING_RE = re.compile(r"^([ \t]*)((?:(?:>|(?:[-*+:]|\d+[.)])(?=[ \t]))[ \t]*)+)(.*)$", re.MULTILINE)
_NESTING_MARK_RE = re.compile(r"[>\-*+:]|\d+")
_DIVIDER_RE = re.compile(r" {0,3}(?:(?:- {0,2}){3,}|(?:\* {0,2}){3,})")  # "- - -", a line across the page
# An abbreviation taken back: "*[x]: ''". When it was never given, one version of
# the parser fails and another swallows the line.
_TAKEN_BACK_RE = re.compile(
    r"""\*\[(?:(?!\*\[|\n[ \t]*\n)[^\\])*\][ ]?:[\s>]*(?:''|"")[ \t]*$""", re.MULTILINE)

# Intra-help-center links are stored ROOT-RELATIVE (/a/{slug}, or / for the home)
# so they survive a move between path mode and a subdomain/custom domain. The
# serving prefix is added here at render time. `/a/` (with the trailing slash)
# never matches an image path like /api/v1/uploads/...
_INTERNAL_HREF_RE = re.compile(r'(href=")(/a/[^"]*|/)(")')


def _to_html(text: str, extra_extensions: Iterable[Extension] = ()) -> str:
    """Markdown -> HTML, not yet sanitized. Text the parser can't handle in
    reasonable time or depth comes out as it was typed."""
    text = _NEW_LINE_RE.sub("\n", _DROPPED_RE.sub("", text))
    if not _is_tangled(text):
        try:
            return _markdown.markdown(text, extensions=[*_MD_EXTENSIONS, *extra_extensions], output_format="html")
        except RecursionError:  # nested in a way _nesting doesn't know
            pass
    typed = escape(text, quote=False).replace("\n", "<br>\n")
    return f"<p>{typed}</p>"


def _is_tangled(text: str) -> bool:
    return bool(_BACKTICK_RUN_RE.search(text) or _TAKEN_BACK_RE.search(text)) or any(
        paragraph.count(opening) > _MAX_OPEN_BRACKETS
        and _most_open(paragraph, opening, closing) > _MAX_OPEN_BRACKETS
        for paragraph in _PARAGRAPH_END_RE.split(text) for opening, closing in _BRACKET_PAIRS
    ) or any(_nesting(line) > _MAX_NESTING for line in _NESTING_RE.finditer(text))


def _nesting(line: re.Match) -> int:
    """How deep the quotes and lists this line starts or continues are."""
    if _DIVIDER_RE.fullmatch(line.group()):
        return 0
    indent, marks, _ = line.groups()
    return len(indent.expandtabs(_INDENT_PER_LEVEL)) // _INDENT_PER_LEVEL + len(_NESTING_MARK_RE.findall(marks))


def _most_open(text: str, opening: str, closing: str) -> int:
    """The most brackets of this kind that are open at once."""
    depth = most = 0
    for char in text:
        if char == opening:
            depth += 1
            most = max(most, depth)
        elif char == closing and depth:
            depth -= 1
    return most


def render_article_html(
    text: str, base_path: str = "", link_paths: Optional[Mapping[str, str]] = None,
    embeds: Optional[rich_media.ArticleEmbeds] = None,
) -> str:
    """Markdown -> sanitized HTML for the public article body. Safe to render
    with Jinja's `| safe` because nh3 strips every tag/attr/scheme off-allowlist
    and rewrites link rel to neutralise tab-nabbing.

    `base_path` is the serving prefix ("" at a domain root, "/help/{slug}" in path
    mode) prepended to root-relative intra-help-center links so cross-article links
    resolve under whichever mode/domain serves the page.

    `link_paths` maps slug -> the path that article is actually served at, for
    the articles whose original URL was preserved on a help-center migration.
    Cross-article links stay STORED as /a/{slug} (stable when a path is later
    edited, and the only form the regex above can prefix) and are resolved here,
    so a link lands directly on the preserved URL instead of via its 301.

    `embeds` is the organization's (rich_media.article_embeds), one per render."""
    if not text or not text.strip():
        return ""
    html = nh3.clean(
        _to_html(text, [embeds.markdown_extension] if embeds else ()),
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        url_schemes=_URL_SCHEMES,
        link_rel="noopener noreferrer nofollow",
    )
    if base_path or link_paths:
        html = _INTERNAL_HREF_RE.sub(
            lambda m: f"{m.group(1)}{base_path}{_resolve_internal_href(m.group(2), link_paths)}{m.group(3)}",
            html,
        )
    return embeds.finish(html) if embeds else html


def _resolve_internal_href(href: str, link_paths: Optional[Mapping[str, str]]) -> str:
    """A stored /a/{slug} link swapped for that article's preserved path, if it
    has one. Unknown slugs (and the "/" home link) pass straight through."""
    if not link_paths or not href.startswith("/a/"):
        return href
    return link_paths.get(href[len("/a/"):], href)


def to_plain_text(text: str) -> str:
    """Strip Markdown/HTML to a single line of readable text (previews, meta
    descriptions, JSON-LD answer text). Images and embeds leave nothing behind."""
    if not text or not text.strip():
        return ""
    html = _to_html(text, rich_media.plain_text_extensions())
    plain = BeautifulSoup(html, "html.parser").get_text(" ")
    return _WHITESPACE_RE.sub(" ", plain).strip()


def excerpt(text: str, length: int = 150) -> str:
    """A short one-line preview of an answer, cut on a word boundary."""
    plain = to_plain_text(text)
    if len(plain) <= length:
        return plain
    return plain[:length].rsplit(" ", 1)[0].rstrip() + "…"


def read_time_minutes(text: str) -> int:
    """Estimated read time in whole minutes (>= 1), ~200 words/min."""
    words = len(to_plain_text(text).split())
    return max(1, round(words / 200))


def read_time_label(text: str) -> str:
    return f"{read_time_minutes(text)} min read"
