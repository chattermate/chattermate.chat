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

Server-side sessions behind the dashboard JWTs.

The tokens are stateless, so on their own signing out only deleted cookies: a
copied access token kept working for its 30 minutes and a refresh token kept
minting new ones for 7 days, and a password change ended nothing. Every token
now names an auth_sessions row in its `sid` claim, and a token is only live
while that row is.

Tokens without a `sid` (issued before this existed, or by the enterprise signup
flow) are accepted until they expire, so deploying this signs nobody out.

None of these functions commit: the session row belongs in the caller's
transaction, alongside whatever it is doing (a login, an org setup, a password
change).
"""

from datetime import datetime, timezone
from typing import Optional, Tuple
from uuid import UUID

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.security import create_access_token, create_refresh_token, verify_token
from app.models.auth_session import AuthSession

ACCESS = "access"
REFRESH = "refresh"


PASSWORD_LOGIN = "password"
SIGNUP = "signup"
SSO_LOGIN = "sso"
# Opened by switching from a live session into a linked member seat (a test
# workspace); its parent_session_id names the session it came from.
TEST_SWITCH = "test_switch"


def mark_signed_in(user) -> None:
    """A person who just signed in (or signed up) is at the dashboard: show them
    available, so handovers reach them. Signing out sets them offline again."""
    user.is_online = True
    user.last_seen = func.now()


# Token claim naming the session a switched session was opened from
PARENT_SID = "psid"


def issue_tokens(
    db: Session, user_id, org_id, sid=None, auth_method=None, identity_id=None, parent_sid=None,
) -> Tuple[str, str]:
    """Return (access_token, refresh_token) for a session.

    Without `sid` a new session is opened (a login), recording how it was
    opened, and with `parent_sid` tied to the session it was switched from.
    With the `sid` of a live session the tokens are re-minted for it (a
    refresh), so revoking it still ends everything that came from the same
    login.
    """
    if sid is None:
        session = AuthSession(
            user_id=_as_uuid(user_id),
            auth_method=auth_method,
            identity_id=identity_id,
            parent_session_id=_as_uuid(parent_sid) if parent_sid is not None else None,
        )
        db.add(session)
        db.flush()
        sid = session.id
    elif parent_sid is None:
        # A refresh keeps the switched-from session's id in the new tokens
        session = db.get(AuthSession, _as_uuid(sid))
        parent_sid = session.parent_session_id if session is not None else None

    token_data = {"sub": str(user_id), "org": str(org_id), "sid": str(sid)}
    if parent_sid is not None:
        # The session switched from, for getting back to it once this
        # session and its user are gone (a deleted test workspace)
        token_data[PARENT_SID] = str(parent_sid)
    return create_access_token(token_data), create_refresh_token(token_data)


def live_payload(db: Session, token: str, expected_type: str) -> Optional[dict]:
    """The token's payload if it is valid, of `expected_type` and not revoked.

    The type check keeps a 7-day refresh token from being used as an access
    token. A token without a `sid` predates sessions and is let through.
    """
    payload = verify_token(token)
    if not payload or payload.get("type") != expected_type:
        return None

    sid = payload.get("sid")
    if sid is None:
        return payload

    session_id = _as_uuid(sid)
    if session_id is None:
        return None
    session = db.query(AuthSession).filter(AuthSession.id == session_id).first()
    if (
        session is None
        or session.revoked_at is not None
        or str(session.user_id) != str(payload.get("sub"))
        or not _parent_live(db, session)
    ):
        return None
    return payload


def _parent_live(db: Session, session: AuthSession) -> bool:
    """A switched-to session is only good while the one it came from is.
    Revoking cascades already; this holds even if a revoke path missed it."""
    if session.parent_session_id is None:
        return True
    return db.query(AuthSession.id).filter(
        AuthSession.id == session.parent_session_id,
        AuthSession.revoked_at.is_(None),
    ).first() is not None


def session_id_of(token: Optional[str]) -> Optional[str]:
    """The `sid` a correctly signed token carries, or None."""
    payload = verify_token(token) if token else None
    return payload.get("sid") if payload else None


def _revoke(db: Session, *criteria) -> None:
    """End every live session matching `criteria`, and the sessions switched
    to from them, in one place so no revoke path can leave a child running."""
    now = datetime.now(timezone.utc)
    ended = [
        row.id for row in db.query(AuthSession.id).filter(AuthSession.revoked_at.is_(None), *criteria)
    ]
    if not ended:
        return
    db.query(AuthSession).filter(AuthSession.id.in_(ended)).update(
        {"revoked_at": now}, synchronize_session=False
    )
    db.query(AuthSession).filter(
        AuthSession.parent_session_id.in_(ended),
        AuthSession.revoked_at.is_(None),
    ).update({"revoked_at": now}, synchronize_session=False)


def _except(keep_sid) -> tuple:
    keep = _as_uuid(keep_sid) if keep_sid is not None else None
    return (AuthSession.id != keep,) if keep is not None else ()


def revoke_session(db: Session, sid) -> None:
    """End one session; both of its tokens stop working."""
    session_id = _as_uuid(sid)
    if session_id is None:
        return
    _revoke(db, AuthSession.id == session_id)


def revoke_identity_sessions(db: Session, identity_id, keep_sid=None) -> None:
    """End every session a linked SSO account opened, except `keep_sid`."""
    _revoke(db, AuthSession.identity_id == _as_uuid(identity_id), *_except(keep_sid))


def revoke_user_sessions(db: Session, user_id, keep_sid=None) -> None:
    """End every session the user has, except `keep_sid` when given."""
    _revoke(db, AuthSession.user_id == _as_uuid(user_id), *_except(keep_sid))


def session_method(db: Session, sid) -> str:
    """How a session was opened, for re-checking the sign-in policy on refresh.
    Sessions from before the record (and legacy tokens) count as password
    sign-ins, which is what they were or what a signup is."""
    session_id = _as_uuid(sid)
    method = None
    if session_id is not None:
        method = db.query(AuthSession.auth_method).filter(AuthSession.id == session_id).scalar()
    return SSO_LOGIN if method == SSO_LOGIN else PASSWORD_LOGIN


def switched_from(db: Session, sid) -> Optional[AuthSession]:
    """The session `sid` was switched to from (TEST_SWITCH), or None when it
    was opened by signing in."""
    session_id = _as_uuid(sid)
    if session_id is None:
        return None
    parent_id = db.query(AuthSession.parent_session_id).filter(AuthSession.id == session_id).scalar()
    if parent_id is None:
        return None
    return db.query(AuthSession).filter(AuthSession.id == parent_id).first()


def revoke_non_sso_sessions(db: Session, user_id) -> None:
    """End every session the user opened other than through SSO."""
    _revoke(
        db,
        AuthSession.user_id == _as_uuid(user_id),
        or_(AuthSession.auth_method.is_(None), AuthSession.auth_method != SSO_LOGIN),
    )


def _as_uuid(value) -> Optional[UUID]:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def session_user_payload(user, role) -> dict:
    """The `user` object a sign-in answers with. The profile picture stays as
    stored: UserResponse signs it on the way out."""
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "organization_id": user.organization_id,
        "profile_pic": user.profile_pic,
        "is_online": user.is_online,
        "last_seen": user.last_seen,
        "is_active": user.is_active,
        "is_linked_member": user.is_linked_member,
        "role": role.to_dict() if role else None,
    }
