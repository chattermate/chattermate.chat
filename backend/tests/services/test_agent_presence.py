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

Someone switched Online counts for handovers only while their dashboard is
still heard from.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import settings
from app.models.fcm_token import FCMToken
from app.models.user import User
from app.services.agent_presence import (
    available_clause,
    heartbeat_interval_seconds,
    is_available,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
TIMEOUT = timedelta(seconds=settings.AGENT_PRESENCE_TIMEOUT_SECONDS)
FRESH = NOW - TIMEOUT + timedelta(seconds=1)
STALE = NOW - TIMEOUT - timedelta(seconds=1)


PHONE_WINDOW = timedelta(hours=settings.AGENT_PHONE_PRESENCE_HOURS)


def device(is_phone, opened=NOW - timedelta(hours=1)):
    return SimpleNamespace(is_phone=is_phone, last_registered_at=opened)


def person(is_online=True, last_seen=FRESH, devices=()):
    return SimpleNamespace(is_online=is_online, last_seen=last_seen, fcm_tokens=list(devices))


def test_online_and_recently_heard_from_is_available():
    assert is_available(person(), NOW)


def test_online_but_gone_quiet_is_not():
    """Closed the tab or the laptop slept without signing out."""
    assert not is_available(person(last_seen=STALE), NOW)


def test_offline_by_choice_stays_offline_however_fresh():
    assert not is_available(person(is_online=False, last_seen=NOW), NOW)


def test_gone_quiet_but_on_their_phone_recently_is_available():
    """The phone locked, so no heartbeat, but push still reaches it."""
    assert is_available(person(last_seen=STALE, devices=[device(True)]), NOW)
    assert is_available(person(last_seen=None, devices=[device(True)]), NOW)


def test_push_to_a_desktop_browser_does_not_keep_someone_available():
    """A laptop browser's token outlives a closed tab or a sleeping laptop."""
    assert not is_available(person(last_seen=STALE, devices=[device(False)]), NOW)


def test_a_phone_app_opened_long_ago_does_not_keep_someone_available():
    """Installed once, then back on the laptop and gone without signing out."""
    long_ago = device(True, opened=NOW - PHONE_WINDOW - timedelta(minutes=1))
    assert not is_available(person(last_seen=STALE, devices=[long_ago]), NOW)
    assert is_available(person(last_seen=STALE, devices=[device(True, opened=NOW - PHONE_WINDOW + timedelta(minutes=1))]), NOW)


def test_the_phone_window_comes_from_settings(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_PHONE_PRESENCE_HOURS", 48)
    opened = device(True, opened=NOW - timedelta(hours=30))
    assert is_available(person(last_seen=STALE, devices=[opened]), NOW)


def test_offline_by_choice_stays_offline_with_their_phone():
    assert not is_available(person(is_online=False, last_seen=STALE, devices=[device(True)]), NOW)


def test_never_seen_is_not_available():
    assert not is_available(person(last_seen=None), NOW)


def test_a_naive_timestamp_is_read_as_utc():
    assert is_available(person(last_seen=FRESH.replace(tzinfo=None)), NOW)
    assert not is_available(person(last_seen=STALE.replace(tzinfo=None)), NOW)


def test_the_timeout_comes_from_settings(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_PRESENCE_TIMEOUT_SECONDS", 600)
    assert is_available(person(last_seen=NOW - timedelta(seconds=500)), NOW)
    assert heartbeat_interval_seconds() == 200


def test_the_dashboard_beats_several_times_per_timeout():
    """A lost beat or two must not drop a present agent out of routing."""
    assert heartbeat_interval_seconds() * 2 < settings.AGENT_PRESENCE_TIMEOUT_SECONDS


def test_the_heartbeat_interval_never_reaches_zero(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_PRESENCE_TIMEOUT_SECONDS", 1)
    assert heartbeat_interval_seconds() == 1


@pytest.fixture
def org_people(db, test_organization):
    now = datetime.now(timezone.utc)

    def add(name, is_online, last_seen, phone=None, opened=None):
        user = User(id=uuid4(), email=f"{name}@example.com", full_name=name,
                    organization_id=test_organization.id, is_online=is_online, last_seen=last_seen)
        db.add(user)
        if phone is not None:
            db.add(FCMToken(user_id=user.id, token=f"token-{name}", is_phone=phone,
                            last_registered_at=opened or now))
        return user

    add("fresh", True, now - TIMEOUT / 2)
    add("stale", True, now - TIMEOUT * 2)
    add("away", False, now)
    add("on-phone", True, now - TIMEOUT * 2, phone=True)
    add("phone-long-ago", True, now - TIMEOUT * 2, phone=True, opened=now - PHONE_WINDOW * 2)
    add("laptop-push", True, now - TIMEOUT * 2, phone=False)
    add("away-on-phone", False, now - TIMEOUT * 2, phone=True)
    db.commit()
    return db


def test_the_query_filter_counts_only_the_people_still_there(org_people):
    names = {u.full_name for u in org_people.query(User).filter(available_clause())}
    assert names == {"fresh", "on-phone"}
