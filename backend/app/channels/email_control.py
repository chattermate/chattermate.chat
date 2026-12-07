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

Mail about the inbox itself, never answered by the AI:

- the forwarding test: we email the support address a one-time token; when it
  comes back to us, mail sent there reaches the inbox, and the organization
  controls that mailbox (the address is then theirs: address_verified)
- a mail provider's forwarding confirmation (Gmail sends a code to the new
  forwarding address): we keep the code for the setup screen, never the link
"""

import asyncio
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Callable, Optional, Tuple

import httpx

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.channels.base import InboundMessage
from app.channels.email import CHECK_HEADER, open_smtp, platform_smtp_config, set_sender
from app.channels.email_state import (
    CHECK, FORWARD_CODE, HINT, HINT_ADDRESS_TAKEN, VERIFIED_AT, forward_address, now_iso, parse_iso,
)
from app.core.config import settings
from app.core.logger import get_logger
from app.core.redis import get_redis
from app.database import close_session, session_off_loop
from app.models.channels import ChannelAccount
from app.repositories.channels import ChannelAccountRepository

logger = get_logger(__name__)

CHECK_TTL = timedelta(minutes=30)
CHECKS_PER_HOUR = 5
# Across all of an organization's inboxes: a test emails whatever address was
# typed, so many inboxes mustn't add up to many emails at someone else
CHECKS_PER_ORG_PER_HOUR = 20
_ORG_CHECKS_KEY = "email_check:org:{}:{}"
_TOKEN_PREFIX = "cm-check-"
_TOKEN_RE = re.compile(rf"{_TOKEN_PREFIX}[A-Za-z0-9_-]{{22}}")
CHECK_SUBJECT = "ChatterMate forwarding test"
CHECK_SENDER_NAME = "ChatterMate"

# Gmail's forwarding confirmation, sent to the address being added
GMAIL_FORWARDING_SENDER = "forwarding-noreply@google.com"
_GMAIL_CODE_RES = (re.compile(r"\(#(\d{6,12})\)"), re.compile(r"confirmation code:\s*(\d{6,12})", re.I))
# Gmail now sends a link instead of a code. Only Google's confirm link ("vf-";
# "uf-" cancels): the user opens what we show while signed in to Gmail.
_GMAIL_CONFIRM_LINK_RE = re.compile(r"https://mail(?:-settings)?\.google\.com/mail/vf-[A-Za-z0-9%_\-\[\].~]+")
# Gmail's page for the link says this once forwarding is allowed
_GMAIL_CONFIRMED_TEXT = "may now forward mail to"
GMAIL_CONFIRM_TIMEOUT = 15
# A code is shown for this long after it arrived
FORWARD_CODE_TTL = timedelta(hours=24)


class CheckRateLimited(Exception):
    """Too many tests sent for this inbox in the last hour."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_check(db: Session, account: ChannelAccount) -> Tuple[str, datetime]:
    """Record a new forwarding test and return its token and expiry. Raises
    CheckRateLimited past CHECKS_PER_HOUR (each test emails an address)."""
    now = datetime.now(timezone.utc)
    # Locked until the new test is saved: two clicks at once count as two
    db.refresh(account, with_for_update=True)
    previous = (account.settings or {}).get(CHECK) or {}
    recent = [t for t in previous.get("sends", []) if (parse_iso(t) or now) > now - timedelta(hours=1)]
    if len(recent) >= CHECKS_PER_HOUR or _org_over_cap(account.organization_id, now):
        db.rollback()
        raise CheckRateLimited()
    token = _TOKEN_PREFIX + secrets.token_urlsafe(16)
    expires_at = now + CHECK_TTL
    ChannelAccountRepository(db).update_settings(account, {CHECK: {
        "token_hash": _hash(token), "sent_at": now.isoformat(),
        "expires_at": expires_at.isoformat(), "sends": [*recent, now.isoformat()],
    }})
    return token, expires_at


def _org_over_cap(organization_id, now: datetime) -> bool:
    """Count one more test for the organization this hour; True past the cap.
    Without Redis only the per-inbox limit applies."""
    client = get_redis()
    if client is None:
        return False
    key = _ORG_CHECKS_KEY.format(organization_id, int(now.timestamp() // 3600))
    try:
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, 2 * 3600)
        return int(pipe.execute()[0]) > CHECKS_PER_ORG_PER_HOUR
    except Exception as e:
        logger.error(f"Organization test-email cap check failed (allowing): {e}")
        return False


def check_message(to_email: str, token: str) -> EmailMessage:
    """The test email. Fixed wording: the address is the customer's input."""
    cfg = check_sender_config()
    message = EmailMessage()
    set_sender(message, cfg)
    message["To"] = to_email
    message["Subject"] = f"{CHECK_SUBJECT} {token}"
    message["Message-ID"] = make_msgid()
    message[CHECK_HEADER] = token
    message.set_content(
        "This email checks that mail sent to this address reaches ChatterMate.\n"
        "You don't need to do anything.\n\n"
        f"Test code: {token}\n"
    )
    return message


def check_sender_config() -> dict:
    """Tests always come from the platform's address: mail a mailbox sends to
    itself isn't forwarded by every provider."""
    return {**platform_smtp_config(settings.FROM_EMAIL), "from_name": CHECK_SENDER_NAME}


async def send_check(to_email: str, token: str) -> None:
    """Send the test email. Raises on failure."""
    message = check_message(to_email, token)
    await asyncio.to_thread(_send, check_sender_config(), message)


def _send(cfg: dict, message: EmailMessage) -> None:
    with open_smtp(cfg) as smtp:
        smtp.send_message(message)


def handle_control_mail(db: Session, account: ChannelAccount, inbound: InboundMessage,
                        sender_authenticated: bool, schedule: Optional[Callable[..., None]] = None) -> bool:
    """True when the mail was about the inbox itself (handled here, never to
    be answered). `schedule` runs follow-up work later, as deliver's does."""
    profile = inbound.profile or {}
    token = _found_token(profile, inbound.text or "")
    if token is not None:
        _complete_check(db, account, token)
        return True
    if (profile.get("email") or "").lower() == GMAIL_FORWARDING_SENDER:
        link = _keep_forward_code(db, account, profile, inbound.text or "", sender_authenticated)
        address = forward_address(account)
        if link and address and schedule is not None:
            schedule(confirm_gmail_forwarding, account.id, link, address)
        return True
    return False


def _found_token(profile: dict, text: str) -> Optional[str]:
    for source in (profile.get("check_token") or "", profile.get("subject") or "", text):
        match = _TOKEN_RE.search(source)
        if match:
            return match.group(0)
    return None


def _complete_check(db: Session, account: ChannelAccount, token: str) -> None:
    check = (account.settings or {}).get(CHECK) or {}
    expires_at = parse_iso(check.get("expires_at"))
    valid = (bool(check.get("token_hash")) and hmac.compare_digest(check["token_hash"], _hash(token))
             and expires_at is not None and expires_at > datetime.now(timezone.utc))
    if not valid:
        logger.info(f"Stale or unknown forwarding test on {account.id}")
        return
    repo = ChannelAccountRepository(db)
    repo.update_settings(account, {VERIFIED_AT: now_iso()}, remove=(CHECK, HINT, FORWARD_CODE))
    if not account.address_verified:
        _claim_address(db, account)
    logger.info(f"Forwarding test passed for email inbox {account.id}")


def _claim_address(db: Session, account: ChannelAccount) -> None:
    """The test proved the mailbox, so the address is this organization's. If
    another organization proved it first, say so instead."""
    try:
        account.address_verified = True
        db.commit()
    except IntegrityError:
        db.rollback()
        db.refresh(account)
        ChannelAccountRepository(db).update_settings(account, {HINT: HINT_ADDRESS_TAKEN})


def _keep_forward_code(db: Session, account: ChannelAccount, profile: dict, text: str,
                       sender_authenticated: bool) -> Optional[str]:
    """Keep Gmail's code or confirm link for the setup screen, and return the
    link to confirm. Only when the mail is proven to be Google's: a forged one
    could show the user a code, or have us open a link, of the forger's."""
    if not sender_authenticated:
        logger.info(f"Unauthenticated Gmail forwarding confirmation dropped on {account.id}")
        return None
    code = gmail_forwarding_code(profile.get("subject") or "", text)
    link = gmail_confirm_link(text)
    if not code and not link:
        logger.warning(f"Gmail forwarding confirmation with no code or link on {account.id}")
        return None
    ChannelAccountRepository(db).update_settings(account, {FORWARD_CODE: {
        "code": code, "confirm_url": link, "provider": "gmail", "received_at": now_iso()}})
    return link


async def confirm_gmail_forwarding(account_id, link: str, address: str) -> None:
    """Press Confirm on Gmail's page for `link`, so the user doesn't have to
    find the link. Gmail's page is a form with one button that posts back to
    the link, with no sign-in. Only when the page names this inbox's own
    forwarding address. On any failure the link stays on the setup screen."""
    try:
        async with httpx.AsyncClient(timeout=GMAIL_CONFIRM_TIMEOUT, follow_redirects=False) as client:
            page = await client.get(link)
            if page.status_code != 200 or address.lower() not in page.text.lower():
                logger.warning(f"Gmail confirm page for {account_id} not as expected ({page.status_code})")
                return
            done = await client.post(link, data={})
        confirmed = done.status_code == 200 and _GMAIL_CONFIRMED_TEXT in done.text and address.lower() in done.text.lower()
    except httpx.HTTPError as e:
        logger.warning(f"Could not confirm Gmail forwarding for {account_id}: {e}")
        return
    if not confirmed:
        logger.warning(f"Gmail did not confirm forwarding for {account_id} ({done.status_code})")
        return
    db = await session_off_loop()
    try:
        repo = ChannelAccountRepository(db)
        account = repo.get_by_id(account_id)
        code = ((account.settings or {}).get(FORWARD_CODE) or {}) if account else {}
        if code.get("confirm_url") == link:
            repo.update_settings(account, {FORWARD_CODE: {**code, "confirmed_at": now_iso()}})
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
    """The code to show, while it is fresh and forwarding isn't proven yet."""
    settings_ = account.settings or {}
    code = settings_.get(FORWARD_CODE)
    if not code or settings_.get(VERIFIED_AT):
        return None
    received = parse_iso(code.get("received_at"))
    if received is None or received < datetime.now(timezone.utc) - FORWARD_CODE_TTL:
        return None
    return code
