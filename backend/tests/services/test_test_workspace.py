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

from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.enterprise_hooks import EnterpriseHookBroken
from app.models.schemas.user import TeammateResponse, UserResponse
from app.models.user import User
from app.services import test_workspace


def _install(monkeypatch, **hooks):
    """Pretend the enterprise module has these hooks (and only these)."""
    def fake_hook(module, name):
        assert module == test_workspace._ENTERPRISE_HOOK
        return hooks.get(name)
    monkeypatch.setattr(test_workspace, "enterprise_hook", fake_hook)


def test_no_enterprise_means_no_test_workspaces(db, monkeypatch):
    _install(monkeypatch)
    assert test_workspace.is_test_workspace(db, uuid4()) is False
    test_workspace.member_deactivated(db, uuid4())  # nothing to call, no error
    test_workspace.member_deleted(db, uuid4())


def test_no_organization_is_never_a_test_workspace(db, monkeypatch):
    _install(monkeypatch, is_test_workspace=lambda *_: pytest.fail("must not be asked"))
    assert test_workspace.is_test_workspace(db, None) is False


def test_the_hook_answers(db, monkeypatch):
    org = uuid4()
    _install(monkeypatch, is_test_workspace=lambda _db, org_id: org_id == org)
    assert test_workspace.is_test_workspace(db, org) is True
    assert test_workspace.is_test_workspace(db, uuid4()) is False


def test_a_failing_hook_reads_as_live(db, monkeypatch):
    """Never limit a live workspace because the lookup broke"""
    def boom(*_):
        raise RuntimeError("db down")
    _install(monkeypatch, is_test_workspace=boom)
    assert test_workspace.is_test_workspace(db, uuid4()) is False


def test_a_broken_hook_reads_as_live(db, monkeypatch):
    def broken(module, name):
        raise EnterpriseHookBroken("missing dependency")
    monkeypatch.setattr(test_workspace, "enterprise_hook", broken)
    assert test_workspace.is_test_workspace(db, uuid4()) is False
    test_workspace.member_deactivated(db, uuid4())


@pytest.mark.parametrize("notice", ["member_deactivated", "member_deleted"])
def test_member_notices_pass_the_user(db, monkeypatch, notice):
    seen = []
    _install(monkeypatch, **{notice: lambda _db, user_id: seen.append(user_id)})
    user_id = uuid4()
    getattr(test_workspace, notice)(db, user_id)
    assert seen == [user_id]


def test_member_deactivated_raises_into_the_callers_transaction(db, monkeypatch):
    def boom(*_):
        raise RuntimeError("half done")
    _install(monkeypatch, member_deactivated=boom)
    with pytest.raises(RuntimeError):
        test_workspace.member_deactivated(db, uuid4())


# Linked member seats

def _seat(db, org, live_user, **extra):
    seat = User(id=uuid4(), is_active=True, organization_id=org.id,
                linked_user_id=live_user.id, full_name="Ann", **extra)
    db.add(seat)
    return seat


@pytest.fixture
def live_user(db, test_organization):
    user = User(id=uuid4(), email="ann@test.com", hashed_password=User.get_password_hash("pw"),
                is_active=True, organization_id=test_organization.id)
    db.add(user)
    db.commit()
    return user


@pytest.mark.parametrize("extra", [{"email": "ann2@test.com"}, {"hashed_password": "x"}])
def test_a_linked_seat_cannot_hold_a_way_to_sign_in(db, test_organization, live_user, extra):
    _seat(db, test_organization, live_user, **extra)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_linked_seat_never_matches_a_password(db, test_organization, live_user):
    seat = _seat(db, test_organization, live_user)
    db.commit()
    assert seat.is_linked_member
    assert not live_user.is_linked_member
    assert seat.verify_password("") is False
    assert seat.verify_password("pw") is False


def test_a_linked_seat_serializes_without_an_email(db, test_organization, live_user):
    seat = _seat(db, test_organization, live_user)
    db.commit()
    assert UserResponse.model_validate(seat).email is None
    assert TeammateResponse.model_validate(seat).email is None



# What a test workspace refuses or says, asked of the enterprise module

ASKS = {
    "allowed_domains_refusal": lambda db, org: test_workspace.allowed_domains_refusal(db, org, ["a.com"]),
    "new_conversation_refusal": lambda db, org: test_workspace.new_conversation_refusal(db, org),
    "ai_off_notice": lambda db, org: test_workspace.ai_off_notice(db, org),
}


@pytest.mark.parametrize("name", ASKS)
def test_a_live_workspace_is_never_asked(db, monkeypatch, name):
    _install(monkeypatch, is_test_workspace=lambda *_: False, **{name: lambda *_: pytest.fail("asked")})
    assert ASKS[name](db, uuid4()) is None


@pytest.mark.parametrize("name", ASKS)
def test_a_test_workspace_gets_the_hooks_answer(db, monkeypatch, name):
    seen = []

    def answer(_db, org_id, *rest):
        seen.append(org_id)
        return "No."

    _install(monkeypatch, is_test_workspace=lambda *_: True, **{name: answer})
    org = uuid4()
    assert ASKS[name](db, str(org)) == "No."  # a socket session's string id
    assert seen == [org]


@pytest.mark.parametrize("name", ASKS)
def test_a_failing_hook_refuses_nothing(db, monkeypatch, name):
    def boom(*_):
        raise RuntimeError("db down")

    _install(monkeypatch, is_test_workspace=lambda *_: True, **{name: boom})
    assert ASKS[name](db, uuid4()) is None


def test_a_string_id_is_checked_and_a_bad_one_is_live(db, monkeypatch):
    org = uuid4()
    _install(monkeypatch, is_test_workspace=lambda _db, org_id: org_id == org)
    assert test_workspace.is_test_workspace(db, str(org)) is True
    assert test_workspace.is_test_workspace(db, "not-an-id") is False
