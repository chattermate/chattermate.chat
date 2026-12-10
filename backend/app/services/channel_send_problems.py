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

Keeping what stops a channel account sending current: set it when the
platform blocks the account or refuses its credentials, diagnose why, clear it
once a message gets through, and tell the business the first time it appears.
"""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from app.channels.base import DeliveryState, SendResult, StatusEvent
from app.channels.meta_base import MetaBaseAdapter, whatsapp_health
from app.channels.send_failures import NUMBER, advice_for_failure, meta_text
from app.channels.whatsapp_send_problems import (
    GENERIC,
    SendProblem,
    health_limits,
    health_says_available,
    problem_from_health,
)
from app.core.logger import get_logger
from app.database import release_connection
from app.models.channels import ChannelAccount, ChannelType
from app.repositories.channels.accounts import (
    ChannelAccountRepository,
    send_problem_checked_at,
    send_problem_record,
)

try:
    # Hosted: email the business the first time a number is blocked
    from app.enterprise.services.send_problem_email import email_send_problem
except ImportError:
    email_send_problem = None

try:
    # Hosted: email the business when a channel has to be reconnected
    from app.enterprise.services.access_lost_email import email_access_lost
except ImportError:
    email_access_lost = None

logger = get_logger(__name__)

# Failed receipts come in bursts while a number is blocked; Meta's health
# check is asked at most this often per account, so the advice still follows
# a cause that changes (a card added, then a lock that needs a review)
RECHECK_AFTER = timedelta(hours=1)

# Running announcements, kept so they aren't collected mid-send
_announcements: Set[asyncio.Task] = set()


async def track_receipt(db: Session, account: ChannelAccount, event: StatusEvent) -> None:
    """Keep the account's send problem in step with a delivery receipt.

    Only a receipt proves anything: the send API accepts messages that fail
    later. A delivered or read message shows the account can send; a failure
    the platform blames on the account shows it cannot."""
    current = send_problem_record(account)
    if event.account_blocked:
        if current and current.code and not _recheck_due(account):
            return
        problem = await diagnose_blocked_receipt(db, account, event)
        if problem is None:
            # Meta's health check didn't answer this time: keep what is known
            problem = current if current and current.code else _from_receipt(event)
        record_send_problem(db, account, problem)
    elif event.status in (DeliveryState.DELIVERED, DeliveryState.READ) and current:
        ChannelAccountRepository(db).set_send_problem(account, None)


async def diagnose_blocked_receipt(db: Session, account: ChannelAccount,
                                   event: StatusEvent) -> Optional[SendProblem]:
    """Why the account is blocked, or None when the health check can't say.

    A receipt only says "locked"; for WhatsApp the number's health check
    usually names the real cause (a missing card). When that check shows
    nothing wrong, the lock is Meta's own. Gives the session's connection back
    before asking Meta, so a burst of failures can't hold the pool."""
    if account.channel_type != ChannelType.WHATSAPP.value:
        return _from_receipt(event)
    try:
        token = MetaBaseAdapter.access_token(account)
    except Exception as e:
        logger.warning(f"No token to check {account.id}'s WhatsApp health: {e}")
        return None
    phone_number_id = account.external_account_id
    release_connection(db)
    health = await whatsapp_health(phone_number_id, token)
    found = problem_from_health(health)
    if found:
        return found
    if health_says_available(health):
        return replace(_from_receipt(event), health_ok=True, limits=health_limits(health))
    return None


def _from_receipt(event: StatusEvent) -> SendProblem:
    return SendProblem(error=event.error or f"{GENERIC.title}.", code=event.error_code)


def track_send(db: Session, account: ChannelAccount, result: SendResult) -> None:
    """Keep the account in step with what the platform just said about a send.

    Expired credentials flag the account for reconnecting. A WhatsApp send
    refused because of the number itself (Meta's test number, missing
    permissions, a policy restriction) is stored as its send problem, so the
    account card and inbox explain it instead of each reply failing alone."""
    if ChannelAccountRepository(db).track_send_result(account, result):
        _announce(account, email_access_lost)
    if result.ok or result.auth_failed or account.channel_type != ChannelType.WHATSAPP.value:
        return
    advice = advice_for_failure(result.error, result.error_code)
    if advice.scope != NUMBER or not advice.code:
        return
    if send_problem_record(account):
        return  # already explained (and the business told); a receipt clears it
    record_send_problem(db, account, SendProblem(
        error=meta_text(result.error) or advice.reason, code=advice.code))


def record_access_lost(db: Session, account: ChannelAccount, error: Optional[str]) -> None:
    """Flag the account for reconnecting (the platform refused its credentials
    outside a send) and, the first time, tell the business."""
    if ChannelAccountRepository(db).record_auth_failure(account, error):
        _announce(account, email_access_lost)


def record_send_problem(db: Session, account: ChannelAccount,
                        problem: Optional[SendProblem]) -> None:
    """Store the problem (None clears it) and, the first time an account
    can't send, tell the business."""
    if ChannelAccountRepository(db).set_send_problem(account, problem):
        logger.warning(f"{account.channel_type} account {account.id} cannot send: "
                       f"{problem.code} {problem.error}")
        _announce(account, email_send_problem)


def _recheck_due(account: ChannelAccount) -> bool:
    checked = send_problem_checked_at(account)
    return checked is None or datetime.now(timezone.utc) - checked >= RECHECK_AFTER


def _announce(account: ChannelAccount,
              email: Optional[Callable[[UUID, UUID], Awaitable[None]]]) -> None:
    if email is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return  # no loop to send from (a script): the dashboard still shows it
    task = loop.create_task(email(account.organization_id, account.id))
    _announcements.add(task)
    task.add_done_callback(_announcements.discard)
