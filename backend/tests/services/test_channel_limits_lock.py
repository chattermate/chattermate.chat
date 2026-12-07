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
"""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.repositories.channels import ChannelAccountRepository
from app.services import channel_limits


def _postgres_session():
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "postgresql"
    return session


def _lock_keys(session):
    return [c.args[1]["key"] for c in session.execute.call_args_list]


class TestLockOrgChannel:
    """Two connects at the same moment must count one after the other: the
    lock is per org and channel, and lasts until the caller commits."""

    def test_takes_a_transaction_lock_for_the_org_and_channel(self):
        session = _postgres_session()
        org = uuid4()

        ChannelAccountRepository(session).lock_org_channel(org, "email")

        statement = str(session.execute.call_args.args[0])
        assert "pg_advisory_xact_lock" in statement
        assert _lock_keys(session) == [f"channel_accounts:{org}:email"]

    def test_other_channels_and_orgs_do_not_wait_on_each_other(self):
        session = _postgres_session()
        org, other_org = uuid4(), uuid4()
        repo = ChannelAccountRepository(session)

        repo.lock_org_channel(org, "email")
        repo.lock_org_channel(org, "whatsapp")
        repo.lock_org_channel(other_org, "email")

        assert len(set(_lock_keys(session))) == 3

    def test_does_nothing_off_postgres(self, db):
        # The SQLite test database has no advisory locks: nothing to take
        ChannelAccountRepository(db).lock_org_channel(uuid4(), "email")


class TestQuotaTakesTheLock:
    @pytest.fixture
    def calls(self, monkeypatch):
        calls = []
        monkeypatch.setattr(ChannelAccountRepository, "lock_org_channel",
                            lambda self, org, channel: calls.append(("lock", channel)))
        monkeypatch.setattr(ChannelAccountRepository, "list_by_org",
                            lambda self, org, channel: calls.append(("count", channel)) or [])
        return calls

    def test_locks_before_it_counts(self, db, calls, monkeypatch):
        monkeypatch.setattr(channel_limits, "feature_limit", lambda db, org, key: 1)

        channel_limits.check_account_quota(db, uuid4(), "email")

        assert calls == [("lock", "email"), ("count", "email")]

    def test_takes_no_lock_without_a_limit(self, db, calls, monkeypatch):
        monkeypatch.setattr(channel_limits, "feature_limit", lambda db, org, key: None)

        channel_limits.check_account_quota(db, uuid4(), "email")

        assert calls == []
