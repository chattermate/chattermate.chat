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

import pytest

from app.api.channels.accounts import to_account_out
from app.channels.base import SendResult
from app.channels.whatsapp_send_problems import SendProblem
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import send_problem, send_problem_record

PIN = SendProblem(error="PIN mismatch", code="133005")


@pytest.fixture
def repo(db):
    return ChannelAccountRepository(db)


@pytest.fixture
def account(repo, test_organization):
    return repo.create_account(
        organization_id=test_organization.id,
        channel_type="whatsapp",
        external_account_id="PN-register",
        credentials={"access_token": "token"},
        display_name="Test Number",
        settings={"meta_app_id": "123"},
    )


def _reloaded(db, repo, account):
    db.expire_all()
    return repo.get_by_id(account.id)


def test_a_new_account_has_no_send_problem(db, account):
    assert send_problem(account) is None
    out = to_account_out(db, account)
    assert out.send_problem is None and out.send_problem_advice is None


def test_a_failure_is_kept_beside_other_settings(db, repo, account):
    assert repo.set_send_problem(account, PIN) is True

    stored = _reloaded(db, repo, account)
    assert send_problem(stored) == "PIN mismatch"
    assert send_problem_record(stored) == PIN
    assert stored.settings["meta_app_id"] == "123"
    out = to_account_out(db, stored)
    assert out.send_problem == "PIN mismatch"
    assert out.send_problem_advice.code == "133005"


def test_only_the_first_problem_counts_as_new_and_keeps_its_first_seen_time(db, repo, account):
    repo.set_send_problem(account, PIN)
    first_seen = _reloaded(db, repo, account).settings["send_problem"]["at"]

    again = repo.set_send_problem(account, SendProblem(error="Payment", code="141006"))

    stored = _reloaded(db, repo, account)
    assert again is False
    assert stored.settings["send_problem"]["at"] == first_seen
    assert send_problem_record(stored).code == "141006"


def test_a_later_successful_register_clears_it(db, repo, account):
    repo.set_send_problem(account, PIN)

    assert repo.set_send_problem(account, None) is False

    assert _reloaded(db, repo, account).settings == {"meta_app_id": "123"}


def test_clearing_a_healthy_account_changes_nothing(db, repo, account):
    assert repo.set_send_problem(account, None) is False
    assert _reloaded(db, repo, account).settings == {"meta_app_id": "123"}


def test_a_row_from_before_codes_were_stored_still_reads(db, repo, account):
    """Rows set before the code was kept hold only Meta's words."""
    repo.update_settings(account, {"send_problem": {
        "error": "Business account has been locked.", "at": "2026-11-24T10:00:00+00:00"}})

    stored = _reloaded(db, repo, account)
    assert send_problem_record(stored) == SendProblem(error="Business account has been locked.")
    assert to_account_out(db, stored).send_problem_advice.title == "Meta is blocking messages from this number"


def test_an_accepted_send_does_not_clear_it(db, repo, account):
    """The send API accepts messages that fail later, so acceptance proves
    nothing about the account."""
    repo.set_send_problem(account, PIN)

    repo.track_send_result(account, SendResult(ok=True, external_message_id="wamid.1"))

    assert send_problem(_reloaded(db, repo, account)) == "PIN mismatch"
