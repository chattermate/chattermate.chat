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

Gmail's forwarding confirmation. Adding a forwarding address in Gmail sends
that address an email to confirm; with a hosted address it comes to us, so
the user never sees it. Gmail once sent a code to type in, and now sends a
link to a page with one Confirm button.

Only mail proven to be Google's (DMARC) is used. We keep a code to show, and
press Confirm on the link for the user, only when Gmail's page names this
inbox's own forwarding address. Anything else Gmail sends is shown on the
setup screen as it came, and the operator is alerted: Gmail changed again.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.orm import Session

from app.channels.email_state import FORWARD_CODE, VERIFIED_AT, forward_address, now_iso, parse_iso
from app.core.logger import get_logger
from app.database import close_session, session_off_loop
from app.models.channels import ChannelAccount
from app.repositories.channels import ChannelAccountRepository
from app.services.ops_alert import alert_ops

logger = get_logger(__name__)

GMAIL_FORWARDING_SENDER = "forwarding-noreply@google.com"
_GMAIL_CODE_RES = (re.compile(r"\(#(\d{6,12})\)"), re.compile(r"confirmation code:\s*(\d{6,12})", re.I))
# Google's confirm link ("vf-"; "uf-" cancels)
# An address as Gmail writes it in its text; a sentence's closing dot is left off
_ADDRESS_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_GMAIL_CONFIRM_LINK_RE = re.compile(r"https://mail(?:-settings)?\.google\.com/mail/vf-[A-Za-z0-9%_\-\[\].~]+")
# Gmail's page for the link says this once forwarding is allowed
_GMAIL_CONFIRMED_TEXT = "may now forward mail to"
GMAIL_CONFIRM_TIMEOUT = 15
GMAIL_MAX_REDIRECTS = 3
# Gmail's email as it came, when we can't read it: enough for its instructions
MESSAGE_CHARS = 3000
# What we kept is shown for this long after it arrived
FORWARD_CODE_TTL = timedelta(hours=24)
ALERT_KIND = "gmail-forwarding-confirmation"


def is_gmail_confirmation(profile: dict) -> bool:
    return (profile.get("email") or "").lower() == GMAIL_FORWARDING_SENDER


def keep_confirmation(db: Session, account: ChannelAccount, profile: dict, text: str,
                      sender_authenticated: bool, schedule: Optional[Callable[..., None]]) -> None:
    """Keep what the setup screen needs from Gmail's email and schedule the
    follow-up: confirming the link, or telling the operator we couldn't."""
    if not sender_authenticated:
        logger.info(f"Unauthenticated Gmail forwarding confirmation dropped on {account.id}")
        return
    code = gmail_forwarding_code(profile.get("subject") or "", text)
    link = gmail_confirm_link(text)
    kept = {"code": code, "confirm_url": link, "provider": "gmail", "received_at": now_iso()}
    if not code and not link:
        kept["message"] = text[:MESSAGE_CHARS]
    ChannelAccountRepository(db).update_settings(account, {FORWARD_CODE: kept})
    if schedule is None:
        return
    address = forward_address(account)
    if link and address:
        if requested_by_inbox(account, profile.get("subject") or "", text):
            schedule(confirm_gmail_forwarding, account.id, link, address)
        else:
            logger.info(f"Gmail forwarding asked by another mailbox on {account.id}; left for the user to confirm")
    elif not code:
        schedule(alert_ops, ALERT_KIND, f"Gmail's forwarding confirmation for email inbox {account.id} "
                                        "had no code or confirm link we know. Gmail may have changed it; "
                                        "the setup screen shows the email as it came.")


def requested_by_inbox(account: ChannelAccount, subject: str, text: str) -> bool:
    """Gmail's email names the mailbox asking to forward. Only the inbox's own
    is confirmed for it: anyone can point their Gmail at a forwarding address,
    which is the business's name and easy to guess."""
    inbox = (account.external_account_id or "").strip().lower()
    return bool(inbox) and inbox in {found.lower() for found in _ADDRESS_RE.findall(f"{subject}\n{text}")}


async def confirm_gmail_forwarding(account_id, link: str, address: str) -> None:
    """Press Confirm on Gmail's page for `link`, so the user doesn't have to
    find the link. Gmail's page is a form with one button that posts back to
    the link, with no sign-in. On any failure the link stays on the setup
    screen and the operator is told."""
    failure = None
    try:
        async with httpx.AsyncClient(timeout=GMAIL_CONFIRM_TIMEOUT, follow_redirects=False) as client:
            page, page_url = await _open_confirm_page(client, link)
            if page.status_code != 200 or address.lower() not in page.text.lower():
                failure = f"Gmail's confirm page was not as expected ({page.status_code})"
            else:
                done = await client.post(page_url, data={})
                if not (done.status_code == 200 and _GMAIL_CONFIRMED_TEXT in done.text
                        and address.lower() in done.text.lower()):
                    failure = f"Gmail did not say it confirmed ({done.status_code})"
    except httpx.HTTPError as e:
        failure = f"Could not reach Gmail: {e}"
    if failure:
        await alert_ops(ALERT_KIND, f"Could not confirm Gmail forwarding for email inbox {account_id}: "
                                    f"{failure}. The setup screen shows the link instead.")
        return
    _mark_confirmed(account_id, link, await session_off_loop())


async def _open_confirm_page(client: httpx.AsyncClient, link: str) -> Tuple[httpx.Response, str]:
    """GET Gmail's confirm page. The link may hop through Google redirects
    (mail-settings.google.com sends you on to mail.google.com); follow them
    only while they stay on Google over https, and return the page with the
    URL its form posts back to."""
    url = link
    page = await client.get(url)
    for _ in range(GMAIL_MAX_REDIRECTS):
        if not page.is_redirect:
            break
        target = urljoin(url, page.headers.get("location", ""))
        if not _is_google_https(target):
            break
        url = target
        page = await client.get(url)
    return page, url


def _is_google_https(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "google.com" or host.endswith(".google.com"))


def _mark_confirmed(account_id, link: str, db: Session) -> None:
    try:
        repo = ChannelAccountRepository(db)
        account = repo.get_by_id(account_id)
        kept = ((account.settings or {}).get(FORWARD_CODE) or {}) if account else {}
        if kept.get("confirm_url") == link:
            repo.update_settings(account, {FORWARD_CODE: {**kept, "confirmed_at": now_iso()}})
        logger.info(f"Gmail forwarding confirmed for email inbox {account_id}")
    finally:
        close_session(db)


def gmail_forwarding_code(subject: str, text: str) -> Optional[str]:
    for pattern, source in zip(_GMAIL_CODE_RES, (subject, text)):
        match = pattern.search(source)
        if match:
            return match.group(1)
    return None


def gmail_confirm_link(text: str) -> Optional[str]:
    match = _GMAIL_CONFIRM_LINK_RE.search(text)
    return match.group(0) if match else None


def current_forward_code(account: ChannelAccount) -> Optional[dict]:
    """What to show, while it is fresh and forwarding isn't proven yet."""
    settings_ = account.settings or {}
    code = settings_.get(FORWARD_CODE)
    if not code or settings_.get(VERIFIED_AT):
        return None
    received = parse_iso(code.get("received_at"))
    if received is None or received < datetime.now(timezone.utc) - FORWARD_CODE_TTL:
        return None
    return code
