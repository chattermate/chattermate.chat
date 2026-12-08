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

Who can take a handover right now. `users.is_online` is the person's own
switch; it stays on when they close the tab or their laptop sleeps without
signing out. The open dashboard refreshes `users.last_seen` with a heartbeat,
so someone counts as available only while the switch is on AND the dashboard
was heard from within AGENT_PRESENCE_TIMEOUT_SECONDS. Nobody's switch is ever
turned off here: when they come back the next heartbeat makes them available
again, and someone who chose Offline stays offline.

A phone is the exception: it locks, its heartbeat stops, yet push still
reaches it. A teammate whose phone app opened within AGENT_PHONE_PRESENCE_HOURS
stays available while their switch is on. The window keeps a phone opened once,
long ago, from making someone routable for good.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, or_

from app.core.config import settings
from app.models.fcm_token import FCMToken
from app.models.user import User

# Beats per timeout window: one or two can be lost (a slow request, a throttled
# background tab) before the person drops out of routing.
_BEATS_PER_TIMEOUT = 3


def presence_cutoff(now: Optional[datetime] = None) -> datetime:
    """Seen before this, the dashboard is gone."""
    now = now or datetime.now(timezone.utc)
    return now - timedelta(seconds=settings.AGENT_PRESENCE_TIMEOUT_SECONDS)


def phone_cutoff(now: Optional[datetime] = None) -> datetime:
    """A phone app last opened before this no longer counts."""
    now = now or datetime.now(timezone.utc)
    return now - timedelta(hours=settings.AGENT_PHONE_PRESENCE_HOURS)


def heartbeat_interval_seconds() -> int:
    """How often the dashboard should say it is still open."""
    return max(1, settings.AGENT_PRESENCE_TIMEOUT_SECONDS // _BEATS_PER_TIMEOUT)


def _as_utc(moment: datetime) -> datetime:
    # SQLite hands timestamps back naive (UTC)
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def _seen_recently(user, now: Optional[datetime]) -> bool:
    if user.last_seen is None:
        return False
    return _as_utc(user.last_seen) >= presence_cutoff(now)


def _reachable_on_phone(user, now: Optional[datetime]) -> bool:
    cutoff = phone_cutoff(now)
    return any(
        device.is_phone and device.last_registered_at is not None
        and _as_utc(device.last_registered_at) >= cutoff
        for device in user.fcm_tokens
    )


def is_available(user, now: Optional[datetime] = None) -> bool:
    """Switched online, and heard from recently or on their phone recently."""
    if not user.is_online:
        return False
    # The token lookup only runs for someone whose dashboard has gone quiet
    return _seen_recently(user, now) or _reachable_on_phone(user, now)


def available_clause(now: Optional[datetime] = None):
    """is_available as a query filter."""
    return and_(
        User.is_online.is_(True),
        or_(
            User.last_seen >= presence_cutoff(now),
            User.fcm_tokens.any(and_(
                FCMToken.is_phone.is_(True),
                FCMToken.last_registered_at >= phone_cutoff(now),
            )),
        ),
    )
