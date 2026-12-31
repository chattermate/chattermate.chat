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

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from uuid import UUID, uuid4

from app.core.auth import revoke_presented_sessions
from app.core.security import create_access_token, verify_token
from app.models.auth_session import AuthSession
from app.models.user import User
from app.services.auth_sessions import (
    ACCESS,
    PARENT_SID,
    REFRESH,
    TEST_SWITCH,
    issue_tokens,
    live_payload,
    revoke_session,
    revoke_user_sessions,
)


def _user(db, org, email):
    user = User(
        id=uuid4(),
        email=email,
        hashed_password="x",
        is_active=True,
        organization_id=org.id,
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def user(db, test_organization):
    return _user(db, test_organization, "one@test.com")


def test_live_payload_checks_the_token_type(db, user):
    access, refresh = issue_tokens(db, user.id, user.organization_id)
    db.commit()

    assert live_payload(db, access, ACCESS)["sub"] == str(user.id)
    assert live_payload(db, refresh, REFRESH)["sub"] == str(user.id)
    assert live_payload(db, access, REFRESH) is None
    assert live_payload(db, refresh, ACCESS) is None


def test_live_payload_rejects_a_session_of_another_user(db, user, test_organization):
    """A sid is only good for the user it was opened for"""
    other = _user(db, test_organization, "two@test.com")
    access, _ = issue_tokens(db, other.id, other.organization_id)
    db.commit()
    sid = verify_token(access)["sid"]

    forged = create_access_token({"sub": str(user.id), "org": str(user.organization_id), "sid": sid})

    assert live_payload(db, forged, ACCESS) is None


@pytest.mark.parametrize("sid", [str(uuid4()), "not-a-uuid"])
def test_live_payload_rejects_an_unknown_session(db, user, sid):
    token = create_access_token({"sub": str(user.id), "org": str(user.organization_id), "sid": sid})

    assert live_payload(db, token, ACCESS) is None


def test_revoke_user_sessions_can_keep_one(db, user, test_organization):
    other = _user(db, test_organization, "two@test.com")
    keep, _ = issue_tokens(db, user.id, user.organization_id)
    drop, _ = issue_tokens(db, user.id, user.organization_id)
    bystander, _ = issue_tokens(db, other.id, other.organization_id)
    db.commit()

    revoke_user_sessions(db, user.id, keep_sid=verify_token(keep)["sid"])
    db.commit()

    assert live_payload(db, keep, ACCESS) is not None
    assert live_payload(db, drop, ACCESS) is None
    assert live_payload(db, bystander, ACCESS) is not None
    assert db.query(AuthSession).filter(AuthSession.revoked_at.isnot(None)).count() == 1


def _switch(db, parent_access, child):
    """A session opened by switching from `parent_access` into `child`'s seat."""
    parent_sid = verify_token(parent_access)["sid"]
    access, refresh = issue_tokens(
        db, child.id, child.organization_id, auth_method=TEST_SWITCH, parent_sid=parent_sid,
    )
    db.commit()
    return access, refresh


@pytest.fixture
def seat(db, test_organization, user):
    linked = User(id=uuid4(), email=None, hashed_password=None, is_active=True,
                  organization_id=test_organization.id, linked_user_id=user.id)
    db.add(linked)
    db.commit()
    return linked


def test_a_switched_session_records_its_parent(db, user, seat):
    live, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, _ = _switch(db, live, seat)

    child = db.get(AuthSession, UUID(verify_token(access)["sid"]))
    assert str(child.parent_session_id) == verify_token(live)["sid"]
    assert child.auth_method == "test_switch"
    assert live_payload(db, access, ACCESS) is not None


def test_a_refreshed_switched_session_still_names_its_parent(db, user, seat):
    live, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, _ = _switch(db, live, seat)

    sid = verify_token(access)["sid"]
    renewed, renewed_refresh = issue_tokens(db, seat.id, seat.organization_id, sid=sid)
    live_sid = verify_token(live)["sid"]
    assert verify_token(renewed)[PARENT_SID] == live_sid
    assert verify_token(renewed_refresh)[PARENT_SID] == live_sid
    # A live session's own tokens never carry one
    assert PARENT_SID not in verify_token(issue_tokens(db, user.id, user.organization_id, sid=live_sid)[0])


@pytest.mark.parametrize("end", ["session", "user"])
def test_ending_the_live_session_ends_the_switched_one(db, user, seat, end):
    live, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, refresh = _switch(db, live, seat)

    if end == "session":
        revoke_session(db, verify_token(live)["sid"])
    else:
        revoke_user_sessions(db, user.id)
    db.commit()

    assert live_payload(db, access, ACCESS) is None
    assert live_payload(db, refresh, REFRESH) is None


def test_keeping_the_live_session_keeps_the_switched_one(db, user, seat):
    """A password change keeps the session it was made from, and what was
    switched to from it"""
    live, _ = issue_tokens(db, user.id, user.organization_id)
    other, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    kept_child, _ = _switch(db, live, seat)
    dropped_child, _ = _switch(db, other, seat)

    revoke_user_sessions(db, user.id, keep_sid=verify_token(live)["sid"])
    db.commit()

    assert live_payload(db, kept_child, ACCESS) is not None
    assert live_payload(db, dropped_child, ACCESS) is None


def test_a_switched_session_dies_with_its_parent_even_without_the_cascade(db, user, seat):
    """Belt and braces: a parent revoked by a path that skipped the cascade"""
    live, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, _ = _switch(db, live, seat)

    db.get(AuthSession, UUID(verify_token(live)["sid"])).revoked_at = datetime.now(timezone.utc)
    db.commit()

    assert live_payload(db, access, ACCESS) is None


def test_ending_a_switched_session_leaves_the_live_one(db, user, seat):
    """Back to live ends only the test session"""
    live, _ = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, _ = _switch(db, live, seat)

    revoke_session(db, verify_token(access)["sid"])
    db.commit()

    assert live_payload(db, live, ACCESS) is not None
    assert live_payload(db, access, ACCESS) is None


def test_signing_out_of_a_switched_session_ends_the_one_it_came_from(db, user, seat):
    """The browser holds only the seat's tokens by then: leaving the live
    session running would leave it with nobody to sign it out."""
    live, live_refresh = issue_tokens(db, user.id, user.organization_id)
    db.commit()
    access, refresh = _switch(db, live, seat)
    request = SimpleNamespace(cookies={"access_token": access, "refresh_token": refresh}, headers={})
    revoke_presented_sessions(db, request)
    db.commit()
    assert live_payload(db, access, ACCESS) is None
    assert live_payload(db, live, ACCESS) is None
    assert live_payload(db, live_refresh, REFRESH) is None
