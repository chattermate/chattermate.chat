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


def person(is_online=True, last_seen=FRESH):
    return SimpleNamespace(is_online=is_online, last_seen=last_seen)


def test_online_and_recently_heard_from_is_available():
    assert is_available(person(), NOW)


def test_online_but_gone_quiet_is_not():
    """Closed the tab or the laptop slept without signing out."""
    assert not is_available(person(last_seen=STALE), NOW)


def test_offline_by_choice_stays_offline_however_fresh():
    assert not is_available(person(is_online=False, last_seen=NOW), NOW)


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

    def add(name, is_online, last_seen):
        user = User(id=uuid4(), email=f"{name}@example.com", full_name=name,
                    organization_id=test_organization.id, is_online=is_online, last_seen=last_seen)
        db.add(user)
        return user

    add("fresh", True, now - TIMEOUT / 2)
    add("stale", True, now - TIMEOUT * 2)
    add("away", False, now)
    db.commit()
    return db


def test_the_query_filter_counts_only_the_people_still_there(org_people):
    names = {u.full_name for u in org_people.query(User).filter(available_clause())}
    assert names == {"fresh"}
