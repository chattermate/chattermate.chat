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

Read what Meta says about a connected WhatsApp number and keep it on the
account: on connect, and again when someone opens the number's card (at most
every few minutes). A blocked health status also becomes the account's send
problem, so the card shows the fix.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.channels.meta_base import MetaBaseAdapter, graph_get
from app.channels.whatsapp_number_status import BASIC_FIELDS, STATUS_FIELDS, kept_fields
from app.channels.whatsapp_send_problems import graph_error_code, health_says_available, problem_from_health
from app.core.logger import get_logger
from app.models.channels import ChannelAccount, ChannelType
from app.repositories.channels.accounts import (
    ChannelAccountRepository, number_status_fields, send_problem_record,
)
from app.services.channel_send_problems import record_send_problem

logger = get_logger(__name__)

# Opening the card again within this reuses what was read
REFRESH_AFTER = timedelta(minutes=5)
# Problems Meta's health check reports while they last (a missing card), so a
# healthy read means they are fixed
CLEARED_BY_HEALTH = frozenset({"141006", "131042"})
# Graph's "nonexisting field" error: an older API version lacks one of ours
_UNKNOWN_FIELD = "100"


async def read_number_fields(phone_number_id: str, access_token: str) -> Optional[dict]:
    """The number's status fields from Meta, or None when it can't be read."""
    ok, data = await graph_get(phone_number_id, access_token, params={"fields": STATUS_FIELDS})
    if not ok and graph_error_code(data) == _UNKNOWN_FIELD:
        ok, data = await graph_get(phone_number_id, access_token, params={"fields": BASIC_FIELDS})
    if not ok:
        logger.info(f"Could not read WhatsApp number {phone_number_id}'s status: {data.get('error')}")
        return None
    return kept_fields(data)


def store_number_status(db: Session, account: ChannelAccount, fields: dict) -> None:
    """Keep the fields, and a block Meta reports as the account's send problem.
    A payment block Meta no longer reports is cleared: the card was added.
    Other problems (a lock, a test number) only a delivered reply clears."""
    ChannelAccountRepository(db).set_number_status(account, fields)
    health = fields.get("health_status")
    found = problem_from_health(health)
    if found:
        record_send_problem(db, account, found)
        return
    current = send_problem_record(account)
    if current and current.code in CLEARED_BY_HEALTH and health_says_available(health):
        record_send_problem(db, account, None)


def refresh_due(account: ChannelAccount, now: Optional[datetime] = None) -> bool:
    stored = number_status_fields(account)
    try:
        checked = datetime.fromisoformat(stored["checked_at"]) if stored else None
    except (KeyError, TypeError, ValueError):
        checked = None
    return checked is None or (now or datetime.now(timezone.utc)) - checked >= REFRESH_AFTER


async def refresh_number_status(db: Session, account: ChannelAccount, *, force: bool = False) -> bool:
    """Read and keep the number's status. Returns whether it was read."""
    if account.channel_type != ChannelType.WHATSAPP.value or not (force or refresh_due(account)):
        return False
    try:
        token = MetaBaseAdapter.access_token(account)
    except Exception as e:
        logger.warning(f"No token to read {account.id}'s WhatsApp number status: {e}")
        return False
    fields = await read_number_fields(account.external_account_id, token)
    if fields is None:
        return False
    store_number_status(db, account, fields)
    return True
