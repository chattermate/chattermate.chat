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

A Meta login, kept on the server from the moment its window opens until it is
connected, so nothing depends on the page that started it surviving.

The page registers the login's state as it opens Meta's window, saying how it
is to be finished and for which workspace. Meta's window lands on our callback
page (frontend/public/meta-oauth-callback.html), which delivers the code here.
The server redeems it at once (services/meta_signup_finish) and keeps the
outcome, which the page asks for until it has it. The page may have been
reloaded, framed inside another site (the Shopify app in Shopify admin, which
reads another localStorage), or closed and opened again meanwhile.

The state is a random value only the page and Meta's window know. Reading the
outcome is bound to whoever registered it; the callback page, which knows the
state from Meta's redirect, may read how far it got (progress), and nothing
else about it. A callback replayed (a link scanner fetching its URL) changes
nothing: the first result stands, and a finished login is not finished again.

Meta can also tell the server that a business finished a signup, with no word
of which login it was (an extension's webhook): for that the relay lists the
logins started lately (recent), and can hold a token the server got some other
way in place of a code (hold_token), so a login is finished as if its window
had come back.
"""

import json
import secrets
import time
from typing import Any, List, Optional, Tuple

from app.core import oauth_state
from app.core.encryption import decrypt_value, encrypt_value
from app.core.logger import get_logger
from app.core.oauth_state import peek_state, pop_state, store_state

logger = get_logger(__name__)

# The browser's crypto.randomUUID()
STATE_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
# Meta's window can take a while (the number is verified by SMS or call); its
# code lasts about ten minutes once issued. As the frontend's SIGNUP_HANDOFF_TTL_MS
RELAY_TTL_SECONDS = 30 * 60
# Longer than any finish takes: a claim still held after this is a finish that
# was lost (the server restarted mid-way), and it may be run again
CLAIM_TTL_SECONDS = 5 * 60
# Our callback page, which a code from our own window is bound to
CALLBACK_PATTERN = r"^https?://[^/?#\s]+/meta-oauth-callback\.html$"
MAX_CODE_LENGTH = 2048
MAX_ERROR_LENGTH = 500

# How the page sees a login: Meta's window is still open, its code is being
# redeemed, or one of the outcomes a finisher returns (services/meta_signup_finish)
WAITING = "waiting"
FINISHING = "finishing"
CONNECTED = "connected"
FAILED = "failed"

_LOGIN = "meta_signup"
_RESULT = "meta_signup_result"
_SESSION = "meta_signup_session"
_CLAIM = "meta_signup_claim"
_OUTCOME = "meta_signup_outcome"
_LATEST = "meta_signup_latest"
_HELD = "meta_signup_held"
# Every login registered lately, by when: a sorted set, as each login's own keys expire
_RECENT_KEY = "meta_signup_recent"
# A held token stands in for a code; nothing Meta sends starts so
HELD_PREFIX = "held:"
HELD_TTL_SECONDS = 10 * 60

# Without Redis (as the state store): state -> when it was registered
_recent_fallback: dict = {}


def register(state: str, owner: str, *, finisher: str, organization_id: str,
             params: Optional[dict] = None, back: Optional[str] = None, person: Optional[str] = None) -> bool:
    """Note a login about to start: `finisher` redeems its code for
    `organization_id` with `params`, and `owner` reads how it went. `back` is
    where the callback page sends someone who can't close it; `person` (who
    started it) finds it again from a page that kept nothing (latest). False
    when the state is already someone else's, or nothing can be stored."""
    login = {"owner": owner, "finisher": finisher, "organization_id": organization_id,
             "params": params or {}, "back": back}
    try:
        if not _store(_LOGIN, state, login):
            return (login_for(state) or {}).get("owner") == owner
        _note_recent(state)
        if person:
            store_state(_LATEST, person, state, ttl_seconds=RELAY_TTL_SECONDS)
        return True
    except Exception as e:
        logger.warning(f"Could not register a Meta signup: {e}")
        return False


def latest(person: str, owner: str) -> Optional[str]:
    """The state of the last login this person started and hasn't seen the end
    of, while it is kept: for a page reloaded where nothing could be written down."""
    try:
        state = peek_state(_LATEST, person)
        return state if state and (login_for(state) or {}).get("owner") == owner else None
    except Exception as e:
        logger.warning(f"Could not read a person's last Meta signup: {e}")
        return None


def forget(person: str, state: str) -> None:
    """The page has shown how the login went: it is no longer this person's latest."""
    try:
        latest_state = pop_state(_LATEST, person)
        if latest_state and latest_state != state:
            # A newer login: put it back
            store_state(_LATEST, person, latest_state, ttl_seconds=RELAY_TTL_SECONDS)
    except Exception as e:
        logger.warning(f"Could not forget a Meta signup: {e}")


def deliver(state: str, code: Optional[str], error: Optional[str]) -> Optional[str]:
    """Keep what Meta sent back for the login with this state: the first
    delivery wins. Kept even before the login is registered (the window can
    outrun it). Returns where the login's page wants people sent back, if known."""
    try:
        _store(_RESULT, state, {"code": code, "error": error})
        return (login_for(state) or {}).get("back")
    except Exception as e:
        logger.warning(f"Could not keep a Meta signup's result: {e}")
        return None


def login_for(state: str) -> Optional[dict]:
    """The registered login, if any."""
    return _read(_LOGIN, state)


def result_for(state: str) -> Optional[dict]:
    """What Meta's window sent back, if it has."""
    return _read(_RESULT, state)


def remember_session(state: str, owner: str, session: dict) -> bool:
    """Keep what Meta's window told the page about the signup (the WhatsApp
    account and number it set up), for finishing it. Only its owner may; the
    first one stands. Meta says it before its window comes back with the code."""
    try:
        return (login_for(state) or {}).get("owner") == owner and _store(_SESSION, state, session)
    except Exception as e:
        logger.warning(f"Could not keep a Meta signup's session: {e}")
        return False


def session_for(state: str) -> dict:
    """What Meta's window told the page, or nothing: often it never hears (on phones)."""
    return _read(_SESSION, state) or {}


def claim(state: str) -> bool:
    """Take the login's code to redeem: True for the one caller that may (a code works once)."""
    try:
        return store_state(_CLAIM, state, json.dumps({"claimed": True}), only_new=True, ttl_seconds=CLAIM_TTL_SECONDS)
    except Exception as e:
        logger.warning(f"Could not claim a Meta signup: {e}")
        return False


def claimed(state: str) -> bool:
    """Whether a finish has the code (and hasn't been lost)."""
    try:
        return _read(_CLAIM, state) is not None
    except Exception as e:
        logger.warning(f"Could not read a Meta signup's claim: {e}")
        return False


def outcome_for(state: str) -> Optional[dict]:
    """How the login ended, if it has."""
    return _read(_OUTCOME, state)


def progress(state: str) -> Optional[dict]:
    """How far the login got, for the callback page (which has no sign-in): its
    status, why it failed and the finisher's name, never the account. None when
    no page registered it, so the page that started it finishes it."""
    try:
        login = login_for(state)
        if not login:
            return None
        outcome = outcome_for(state) or {"status": FINISHING if result_for(state) else WAITING}
        error = outcome.get("error") if outcome["status"] == FAILED else None
        return {"status": outcome["status"], "finisher": login.get("finisher"), "error": error}
    except Exception as e:
        logger.warning(f"Could not read a Meta signup's progress: {e}")
        return None


def save_outcome(state: str, outcome: dict) -> None:
    """How the login ended: the first word stands (a finish run again can't undo it)."""
    try:
        _store(_OUTCOME, state, outcome)
    except Exception as e:
        logger.error(f"Could not keep a Meta signup's outcome: {e}")


def settle_choice(state: str, outcome: dict, choosing: str) -> None:
    """A login that ended on a choice for the person (`choosing`, its status)
    ends again once they made it: the page's other views see how."""
    try:
        if (outcome_for(state) or {}).get("status") == choosing:
            store_state(_OUTCOME, state, json.dumps(outcome), ttl_seconds=RELAY_TTL_SECONDS)
    except Exception as e:
        logger.error(f"Could not keep a Meta signup's outcome: {e}")


def status(state: str, owner: str) -> Optional[dict]:
    """How the login is going, for whoever registered it; None for anyone else
    or once it has been forgotten."""
    try:
        if (login_for(state) or {}).get("owner") != owner:
            return None
        outcome = outcome_for(state)
        if outcome:
            return outcome
        return {"status": FINISHING if result_for(state) else WAITING}
    except Exception as e:
        logger.warning(f"Could not read a Meta signup's progress: {e}")
        return None


def recent() -> List[Tuple[str, dict]]:
    """The logins registered in the last RELAY_TTL_SECONDS that are still kept,
    oldest first, with when each was registered (`registered_at`)."""
    try:
        since = time.time() - RELAY_TTL_SECONDS
        redis_client = oauth_state.get_redis()
        if redis_client is not None:
            found = redis_client.zrangebyscore(_RECENT_KEY, since, "+inf", withscores=True)
        else:
            found = sorted(((s, at) for s, at in _recent_fallback.items() if at >= since), key=lambda e: e[1])
        logins = []
        for raw, at in found:
            state = raw.decode() if isinstance(raw, bytes) else raw
            login = login_for(state)
            if login:
                logins.append((state, {**login, "registered_at": at}))
        return logins
    except Exception as e:
        logger.warning(f"Could not list recent Meta signups: {e}")
        return []


def hold_token(token: str) -> Optional[str]:
    """Keep a token got without a code (encrypted, for a few minutes), and
    return what stands in for the code: a finisher redeems it as one
    (held_token). None when it can't be kept."""
    code = HELD_PREFIX + secrets.token_urlsafe(32)
    try:
        if store_state(_HELD, code, encrypt_value(token), only_new=True, ttl_seconds=HELD_TTL_SECONDS):
            return code
    except Exception as e:
        logger.error(f"Could not hold a Meta signup's token: {e}")
    return None


def held_token(code: Optional[str]) -> Optional[str]:
    """The token a held code stands for, taken once; None for any other code."""
    if not code or not code.startswith(HELD_PREFIX):
        return None
    try:
        return decrypt_value(pop_state(_HELD, code))
    except Exception as e:
        logger.error(f"Could not read a Meta signup's held token: {e}")
        return None


def _note_recent(state: str) -> None:
    """Listed for recent(); the login stands without it."""
    now = time.time()
    try:
        redis_client = oauth_state.get_redis()
        if redis_client is None:
            for old in [s for s, at in _recent_fallback.items() if at < now - RELAY_TTL_SECONDS]:
                _recent_fallback.pop(old, None)
            _recent_fallback[state] = now
            return
        pipe = redis_client.pipeline()
        pipe.zadd(_RECENT_KEY, {state: now})
        pipe.zremrangebyscore(_RECENT_KEY, "-inf", now - RELAY_TTL_SECONDS)
        pipe.expire(_RECENT_KEY, RELAY_TTL_SECONDS)
        pipe.execute()
    except Exception as e:
        logger.warning(f"Could not list a Meta signup as recent: {e}")


def _store(kind: str, state: str, value: Any) -> bool:
    return store_state(kind, state, json.dumps(value), only_new=True, ttl_seconds=RELAY_TTL_SECONDS)


def _read(kind: str, state: str) -> Optional[dict]:
    raw = peek_state(kind, state)
    return json.loads(raw) if raw else None
