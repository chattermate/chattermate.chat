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

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.orm.attributes import set_committed_value

from app.channels.base import DeliveryState, SendResult, StatusEvent
from app.channels.whatsapp_send_problems import SendProblem
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import send_problem_record
from app.services import channel_send_problems
from app.services.channel_send_problems import record_send_problem, track_receipt

NO_CARD = {"can_send_message": "BLOCKED", "entities": [
    {"entity_type": "WABA", "can_send_message": "BLOCKED", "errors": [
        {"error_code": 141006, "error_description": "There is an error with the payment method."}]},
    {"entity_type": "BUSINESS", "can_send_message": "LIMITED", "errors": [
        {"error_code": 141010, "error_description": "Not verified."}]},
]}
AVAILABLE = {"can_send_message": "AVAILABLE", "entities": []}


@pytest.fixture
def repo(db):
    return ChannelAccountRepository(db)


@pytest.fixture
def account(repo, test_organization):
    return repo.create_account(
        organization_id=test_organization.id,
        channel_type="whatsapp",
        external_account_id="PN-receipts",
        credentials={"access_token": "token"},
        display_name="Shop",
    )


@pytest.fixture
def health(monkeypatch):
    mock = AsyncMock(return_value=None)
    monkeypatch.setattr(channel_send_problems, "whatsapp_health", mock)
    return mock


@pytest.fixture
def emails(monkeypatch):
    """The hosted email hook, as if installed."""
    sent = []

    async def email_send_problem(organization_id, account_id):
        sent.append(account_id)

    monkeypatch.setattr(channel_send_problems, "email_send_problem", email_send_problem)
    return sent


@pytest.fixture
def lost_emails(monkeypatch):
    """The hosted email hook for a lost connection, as if installed."""
    sent = []

    async def email_access_lost(organization_id, account_id):
        sent.append((organization_id, account_id))

    monkeypatch.setattr(channel_send_problems, "email_access_lost", email_access_lost)
    return sent


def _receipt(status, **overrides):
    return StatusEvent(external_account_id="PN-receipts", external_message_id="wamid.1",
                       recipient_id="27000", status=status, **overrides)


def _locked():
    return _receipt(DeliveryState.FAILED, error="Business account has been locked.",
                    error_code="131031", account_blocked=True)


def _reloaded(db, repo, account):
    db.expire_all()
    return repo.get_by_id(account.id)


async def _drain():
    """Let announcement tasks run."""
    import asyncio
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_a_lock_is_explained_by_the_health_check(db, repo, account, health, emails):
    """DustAndFry: the receipt says 'locked', health says no card."""
    health.return_value = NO_CARD

    await track_receipt(db, account, _locked())

    problem = send_problem_record(_reloaded(db, repo, account))
    assert problem.code == "141006" and problem.limits == ("141010",)
    health.assert_awaited_once_with("PN-receipts", "token")


@pytest.mark.asyncio
async def test_a_lock_health_cannot_explain_needs_a_review(db, repo, account, health, emails):
    """Legends and Legacies: health all AVAILABLE, replies still 'locked'."""
    health.return_value = AVAILABLE

    await track_receipt(db, account, _locked())

    problem = send_problem_record(_reloaded(db, repo, account))
    assert problem == SendProblem(error="Business account has been locked.", code="131031",
                                  health_ok=True)


@pytest.mark.asyncio
async def test_unreadable_health_keeps_the_receipts_code(db, repo, account, health, emails):
    await track_receipt(db, account, _locked())

    problem = send_problem_record(_reloaded(db, repo, account))
    assert problem == SendProblem(error="Business account has been locked.", code="131031")


@pytest.mark.asyncio
async def test_the_business_is_told_once_not_on_every_failure(db, repo, account, health, emails):
    health.return_value = NO_CARD

    await track_receipt(db, account, _locked())
    await _drain()
    # A burst of failures: no new health check inside the recheck window
    await track_receipt(db, account, _locked())
    await track_receipt(db, account, _locked())
    await _drain()

    assert emails == [account.id]
    assert health.await_count == 1


@pytest.mark.asyncio
async def test_after_an_hour_the_cause_is_checked_again(db, repo, account, health, emails):
    """A card added, then a lock only a review clears: the advice follows."""
    health.return_value = NO_CARD
    await track_receipt(db, account, _locked())
    stored = _reloaded(db, repo, account)
    stale = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    repo.update_settings(stored, {"send_problem": {**stored.settings["send_problem"], "checked_at": stale}})

    health.return_value = AVAILABLE
    await track_receipt(db, _reloaded(db, repo, account), _locked())
    await _drain()

    problem = send_problem_record(_reloaded(db, repo, account))
    assert problem.code == "131031" and problem.health_ok is True
    assert emails == [account.id]  # still the same episode


@pytest.mark.asyncio
async def test_a_stored_problem_without_a_code_is_diagnosed_again(db, repo, account, health, emails):
    """Rows from before codes were stored get one on the next failure."""
    repo.update_settings(account, {"send_problem": {
        "error": "Business account has been locked.", "at": datetime.now(timezone.utc).isoformat()}})
    health.return_value = NO_CARD

    await track_receipt(db, _reloaded(db, repo, account), _locked())
    await _drain()

    assert send_problem_record(_reloaded(db, repo, account)).code == "141006"
    assert emails == []  # not new: the business already had it


@pytest.mark.parametrize("status", [DeliveryState.DELIVERED, DeliveryState.READ])
@pytest.mark.asyncio
async def test_a_delivered_or_read_receipt_clears_it(db, repo, account, health, emails, status):
    repo.set_send_problem(account, SendProblem(error="x", code="141006"))

    await track_receipt(db, account, _receipt(status))

    assert send_problem_record(_reloaded(db, repo, account)) is None


@pytest.mark.asyncio
async def test_a_problem_that_comes_back_is_announced_again(db, repo, account, health, emails):
    health.return_value = NO_CARD
    await track_receipt(db, account, _locked())
    await track_receipt(db, _reloaded(db, repo, account), _receipt(DeliveryState.DELIVERED))
    await track_receipt(db, _reloaded(db, repo, account), _locked())
    await _drain()

    assert emails == [account.id, account.id]


@pytest.mark.asyncio
async def test_a_sent_receipt_proves_nothing(db, repo, account, health, emails):
    repo.set_send_problem(account, SendProblem(error="x", code="141006"))

    await track_receipt(db, account, _receipt(DeliveryState.SENT))

    assert send_problem_record(_reloaded(db, repo, account)) is not None


@pytest.mark.asyncio
async def test_a_failure_about_one_message_leaves_it_alone(db, repo, account, health, emails):
    await track_receipt(db, account, _receipt(
        DeliveryState.FAILED, error="Re-engagement message", error_code="131047"))

    assert send_problem_record(_reloaded(db, repo, account)) is None
    health.assert_not_awaited()


@pytest.mark.asyncio
async def test_without_the_email_hook_nothing_is_sent(db, repo, account, health, monkeypatch):
    monkeypatch.setattr(channel_send_problems, "email_send_problem", None)

    record_send_problem(db, account, SendProblem(error="x", code="141006"))

    assert send_problem_record(_reloaded(db, repo, account)).code == "141006"


def test_recording_outside_an_event_loop_skips_the_email(db, repo, account, monkeypatch):
    hook = MagicMock()
    monkeypatch.setattr(channel_send_problems, "email_send_problem", hook)

    record_send_problem(db, account, SendProblem(error="x", code="141006"))

    hook.assert_not_called()
    assert send_problem_record(_reloaded(db, repo, account)) is not None


@pytest.mark.asyncio
async def test_an_unanswered_recheck_keeps_the_known_cause(db, repo, account, health, emails):
    """A Graph hiccup at the hourly recheck mustn't swap 'add a card' for vaguer advice."""
    health.return_value = NO_CARD
    await track_receipt(db, account, _locked())
    stored = _reloaded(db, repo, account)
    stale = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    repo.update_settings(stored, {"send_problem": {**stored.settings["send_problem"], "checked_at": stale}})

    health.return_value = None
    await track_receipt(db, _reloaded(db, repo, account), _locked())

    stored = _reloaded(db, repo, account)
    assert send_problem_record(stored).code == "141006"
    assert stored.settings["send_problem"]["checked_at"] != stale


@pytest.mark.asyncio
async def test_the_connection_is_given_back_before_asking_meta(db, repo, account, health, emails, monkeypatch):
    """Failed receipts come in bursts: none may hold a pool slot across a Graph call."""
    order = []
    monkeypatch.setattr(channel_send_problems, "release_connection", lambda _db: order.append("release"))

    async def ask(*_):
        order.append("graph")
        return NO_CARD
    health.side_effect = ask

    await track_receipt(db, account, _locked())

    assert order == ["release", "graph"]


def test_a_problem_that_could_not_be_saved_is_not_announced(db, repo, account, monkeypatch):
    hook = MagicMock()
    monkeypatch.setattr(channel_send_problems, "email_send_problem", hook)
    monkeypatch.setattr(repo.__class__, "update_settings", MagicMock(side_effect=RuntimeError("db down")))

    assert repo.set_send_problem(account, SendProblem(error="x", code="141006")) is False


class TestTrackSend:
    """A send Meta refuses because of the number itself is the number's problem,
    not just that message's: the card and inbox say so."""

    def test_test_number_refusal_is_stored_on_the_account(self, db, account, emails):
        refused = SendResult(ok=False, error="(#131030) Recipient phone number not in allowed list",
                             error_code=131030)
        channel_send_problems.track_send(db, account, refused)
        problem = send_problem_record(account)
        assert problem.code == "131030"
        assert problem.error == "Recipient phone number not in allowed list"

    def test_a_message_level_refusal_leaves_the_account_alone(self, db, account, emails):
        channel_send_problems.track_send(db, account, SendResult(
            ok=False, error="(#131047) Re-engagement message", error_code=131047))
        channel_send_problems.track_send(db, account, SendResult(ok=False, error="timeout"))
        assert send_problem_record(account) is None

    def test_an_expired_token_flags_reconnect_not_a_send_problem(self, db, account, emails):
        channel_send_problems.track_send(db, account, SendResult(
            ok=False, error="Session has expired", error_code=190, auth_failed=True))
        assert send_problem_record(account) is None
        assert (account.settings or {}).get("auth_failure")

    def test_a_known_problem_is_kept(self, db, account, emails):
        record_send_problem(db, account, SendProblem(error="payment", code="141006"))
        channel_send_problems.track_send(db, account, SendResult(
            ok=False, error="(#10) Application does not have permission", error_code=10))
        assert send_problem_record(account).code == "141006"

    def test_only_whatsapp_numbers(self, db, repo, test_organization, emails):
        page = repo.create_account(organization_id=test_organization.id, channel_type="messenger",
                                   external_account_id="PAGE1", credentials={"access_token": "t"})
        channel_send_problems.track_send(db, page, SendResult(
            ok=False, error="(#10) Application does not have permission", error_code=10))
        assert send_problem_record(page) is None


# What Meta answered for a Page whose connecting person lost their role on it
PAGE_ROLE_LOST = SendResult(
    ok=False, auth_failed=True, error_code=190,
    error="The user must be an administrator, editor, or moderator of the page in order to impersonate it.")


class TestAccessLost:
    """The business hears once when a channel has to be reconnected, and again
    only when it breaks after being fixed."""

    @pytest.fixture(params=["messenger", "instagram", "whatsapp", "telegram", "slack", "line", "email", "sms"])
    def channel(self, request, repo, test_organization):
        return repo.create_account(
            organization_id=test_organization.id, channel_type=request.param,
            external_account_id="ACC-1", credentials={"access_token": "t"})

    @pytest.mark.asyncio
    async def test_every_channel_is_announced_once(self, db, channel, lost_emails):
        for _ in range(3):
            channel_send_problems.track_send(db, channel, PAGE_ROLE_LOST)
        await _drain()
        assert lost_emails == [(channel.organization_id, channel.id)]

    @pytest.mark.asyncio
    async def test_announced_again_after_reconnecting_and_failing(self, db, repo, channel, lost_emails):
        channel_send_problems.track_send(db, channel, PAGE_ROLE_LOST)
        repo.update_credentials(channel, {"access_token": "new"})
        channel_send_problems.track_send(db, channel, PAGE_ROLE_LOST)
        await _drain()
        assert len(lost_emails) == 2

    @pytest.mark.asyncio
    async def test_of_two_replies_failing_at_once_one_announces(self, db, account, lost_emails):
        """The second reply read the account before the first one flagged it."""
        healthy = dict(account.settings or {})
        channel_send_problems.track_send(db, account, PAGE_ROLE_LOST)
        set_committed_value(account, "settings", healthy)  # what the second still has in hand
        channel_send_problems.track_send(db, account, PAGE_ROLE_LOST)
        await _drain()
        assert len(lost_emails) == 1

    @pytest.mark.asyncio
    async def test_a_late_refusal_of_the_old_token_leaves_a_reconnected_account_alone(
            self, db, repo, account, lost_emails):
        old = account.encrypted_credentials
        repo.update_credentials(account, {"access_token": "new"})
        set_committed_value(account, "encrypted_credentials", old)  # what the slow send loaded
        channel_send_problems.track_send(db, account, PAGE_ROLE_LOST)
        await _drain()
        assert lost_emails == []
        assert not account.settings.get("auth_failure")

    @pytest.mark.asyncio
    async def test_outside_a_send(self, db, account, lost_emails):
        """Reading templates finds the refused token too."""
        channel_send_problems.record_access_lost(db, account, "Authentication Error")
        channel_send_problems.record_access_lost(db, account, "Authentication Error")
        await _drain()
        assert len(lost_emails) == 1

    @pytest.mark.asyncio
    async def test_a_refused_message_is_not_announced(self, db, account, lost_emails):
        channel_send_problems.track_send(db, account, SendResult(ok=False, error="timeout"))
        await _drain()
        assert lost_emails == []

    @pytest.mark.asyncio
    async def test_without_the_hook_the_account_is_still_flagged(self, db, account, monkeypatch):
        monkeypatch.setattr(channel_send_problems, "email_access_lost", None)
        channel_send_problems.track_send(db, account, PAGE_ROLE_LOST)
        assert account.settings["auth_failure"]["error"] == PAGE_ROLE_LOST.error

    @pytest.mark.asyncio
    async def test_a_flag_that_could_not_be_saved_is_not_announced(self, db, account, lost_emails, monkeypatch):
        monkeypatch.setattr(ChannelAccountRepository, "update_settings", MagicMock(side_effect=RuntimeError("db down")))
        channel_send_problems.track_send(db, account, PAGE_ROLE_LOST)
        await _drain()
        assert lost_emails == []
