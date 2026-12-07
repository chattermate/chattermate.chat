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

Raw RFC 5322 email (as a mail server stores it) to a channel message: the
plain-text body, or the HTML one as text, with quoted history cut. Attachments
aren't kept; the text names them so the team knows to look in the mailbox.
"""

import re
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from typing import List, Optional

from bs4 import BeautifulSoup

from app.channels.base import InboundMessage
from app.channels.email import CHECK_HEADER, build_inbound, is_auto_generated, strip_quoted_reply
from app.core.logger import get_logger

logger = get_logger(__name__)

# Longest body kept for the agent; the rest of a very long mail is cut
MAX_TEXT_CHARS = 20_000
_BLANK_RUNS = re.compile(r"\n{3,}")


@dataclass
class ParsedEmail:
    """One parsed email: the channel message, and what deciding its route needs."""
    inbound: InboundMessage
    auto_generated: bool


def parse_mime(raw: bytes) -> Optional[ParsedEmail]:
    """Parse raw email bytes. None when it has no sender or no text at all,
    or can't be parsed."""
    try:
        message = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception as e:
        logger.warning(f"Unparseable email: {e}")
        return None
    sender_name, sender_email = parseaddr(_header(message, "From"))
    sender_email = (sender_email or "").strip().lower()
    if "@" not in sender_email:
        return None
    text = _with_attachment_note(strip_quoted_reply(_body_text(message)), _attachment_names(message))
    if not text:
        return None
    headers_text = "\n".join(f"{key}: {value}" for key, value in message.items())
    inbound = build_inbound(
        sender_email, sender_name, _header(message, "Subject"), text[:MAX_TEXT_CHARS],
        _header(message, "Message-ID"),
        in_reply_to=_header(message, "In-Reply-To"),
        references=_header(message, "References"),
        check_token=_header(message, CHECK_HEADER),
    )
    return ParsedEmail(inbound=inbound, auto_generated=is_auto_generated(headers_text))


def _header(message: EmailMessage, name: str) -> str:
    """A header as text; a malformed one reads as empty rather than failing."""
    try:
        value = message.get(name)
    except Exception:
        return ""
    return " ".join(str(value).split()) if value is not None else ""


def _body_text(message: EmailMessage) -> str:
    """The plain-text body, else the HTML body as text, else ''."""
    for subtype in ("plain", "html"):
        part = message.get_body(preferencelist=(subtype,))
        if part is None:
            continue
        try:
            content = part.get_content()
        except Exception as e:
            logger.info(f"Undecodable {subtype} body: {e}")
            continue
        text = _html_text(content) if subtype == "html" else content
        if text.strip():
            return _BLANK_RUNS.sub("\n\n", text).strip()
    return ""


def _html_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    return soup.get_text("\n")


def _attachment_names(message: EmailMessage) -> List[str]:
    names = []
    for part in message.iter_attachments():
        names.append(part.get_filename() or part.get_content_type())
    return names


def _with_attachment_note(text: str, names: List[str]) -> str:
    if not names:
        return text
    note = "[Attachments not shown here: " + ", ".join(names) + "]"
    return f"{text}\n\n{note}" if text else note
