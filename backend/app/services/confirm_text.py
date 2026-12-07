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

A confirm card's text filled from the page's context, so one action can show
each visitor their own country's terms:
"I accept the [terms]({{ctx.terms_url}})".

The values come from what the page sent (setContext), never from the model, so
a reply still can't change what the visitor agrees to. The filled text passes
the same checks as a saved one, and the visitor never sees a "{{...}}".
"""

import json
import re
from typing import Any, Mapping, Optional
from urllib.parse import urlparse

from app.core.logger import get_logger
from app.models.schemas.agent_action import SAFE_LINK_PATTERN, confirm_text_problem
from app.utils.text_template import LEFTOVER_BRACES, TEMPLATE_VARIABLE

logger = get_logger(__name__)

# An inline link or image whose address uses a page value, with an optional
# title: [terms]({{ctx.terms_url}}), ![logo]({{ctx.logo}} "Logo")
CONTEXT_LINK = re.compile(
    r"(?P<bang>!?)\[(?P<label>[^\]\n]*)\]\(\s*<?"
    r"(?P<target>(?:" + TEMPLATE_VARIABLE.pattern + r"|[^\s()<>{}])+)>?"
    r"(?P<title>\s+\"[^\"\n]*\")?\s*\)"
)
# Characters a filled address can't hold without breaking out of its link
_UNSAFE_IN_ADDRESS = re.compile(r"[\s()<>\[\]]")
NO_VALUES: Mapping[str, Any] = {}


def _value(context: Mapping[str, Any], source: str, name: str) -> str:
    """A page value as text. Braces are taken out, so a value can't bring in a
    variable of its own or show the visitor a "{{"."""
    value = context.get(name) if source == "ctx" else None
    if value is None:
        return ""
    # As the page wrote it: true, not Python's True
    text = json.dumps(value) if isinstance(value, bool) else str(value)
    return LEFTOVER_BRACES.sub("", text).strip()


def _fill_variables(text: str, context: Mapping[str, Any]) -> str:
    return TEMPLATE_VARIABLE.sub(lambda m: _value(context, m.group(1), m.group(2)), text)


def _is_web_address(url: str) -> bool:
    return (bool(SAFE_LINK_PATTERN.match(url)) and bool(urlparse(url).netloc)
            and not _UNSAFE_IN_ADDRESS.search(url))


def _fill_link(match: re.Match, context: Mapping[str, Any]) -> str:
    """The link with its address filled, or just its words when the value is
    missing or isn't an http(s) address."""
    target = match.group("target")
    if not TEMPLATE_VARIABLE.search(target):
        return match.group(0)
    url = _fill_variables(target, context)
    label = match.group("label")
    if not _is_web_address(url):
        return label
    return f"{match.group('bang')}[{label}]({url}{match.group('title') or ''})"


def _fill(template: str, links: Mapping[str, Any], words: Mapping[str, Any]) -> str:
    """Links filled from `links`, then the values in the words from `words`.
    The spaces are left alone: Markdown shows a run of them as one, and
    tidying would break a line break or a nested list."""
    linked = CONTEXT_LINK.sub(lambda m: _fill_link(m, links), template)
    return _fill_variables(linked, words).strip()


def fill_confirm_text(template: Optional[str], context: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The card's text with the page's values in.

    A link whose value is missing or not an http(s) address shows its words
    only. If the filled text then fails the usual checks (too long, HTML, a bad
    link), the values in the words are left out but the links kept; then every
    value is left out; and if even that fails, there is no text and the card
    asks its own question."""
    if not template or not TEMPLATE_VARIABLE.search(template):
        return template
    context = context or NO_VALUES
    for links, words in ((context, context), (context, NO_VALUES), (NO_VALUES, NO_VALUES)):
        filled = _fill(template, links, words)
        problem = confirm_text_problem(filled) if filled else "empty"
        if problem is None:
            return filled
        logger.info(f"Confirm text with page values not shown ({problem}); trying with fewer values")
    return None
