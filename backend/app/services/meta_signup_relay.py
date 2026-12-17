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

A Meta login's result, carried through the server when the page that started
the login can't hear it in the browser.

The login's popup lands on our callback page (frontend/public/meta-oauth-callback.html),
which hands the code back by message and by localStorage. A page framed inside
another site (the Shopify app inside Shopify admin) reads a separate
localStorage from the callback page's, and Shopify's mobile app opens the popup
in another browser altogether, so neither reaches it. So the page registers its
login's state here as it opens the popup, the callback page delivers what came
back, and the page takes it when it next looks.

The state is a random value only the page and Meta's window know. Taking is
bound to whoever registered it, so a state seen elsewhere can't be used to
connect the signup's number to another account.
"""

import json
from typing import Optional, TypedDict

from app.core.logger import get_logger
from app.core.oauth_state import peek_state, pop_state, store_state

logger = get_logger(__name__)

# The browser's crypto.randomUUID()
STATE_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
# Meta's window can take a while (the number is verified by SMS or call); its
# code lasts about ten minutes once issued. As the frontend's SIGNUP_HANDOFF_TTL_MS
RELAY_TTL_SECONDS = 30 * 60
MAX_CODE_LENGTH = 2048
MAX_ERROR_LENGTH = 500

_LOGIN = "meta_signup"
_RESULT = "meta_signup_result"


class SignupResult(TypedDict):
    code: Optional[str]
    error: Optional[str]


def register(state: str, owner: str, back: Optional[str] = None) -> bool:
    """Note a login about to start, for `owner` to take its result. `back` is
    where the callback page sends someone who can't close it. False when the
    state is already someone else's, or nothing can be stored."""
    try:
        if store_state(_LOGIN, state, json.dumps({"owner": owner, "back": back}), only_new=True,
                       ttl_seconds=RELAY_TTL_SECONDS):
            return True
        return _login(state).get("owner") == owner
    except Exception as e:
        logger.warning(f"Could not register a Meta signup for the server's way back: {e}")
        return False


def deliver(state: str, code: Optional[str], error: Optional[str]) -> Optional[str]:
    """Keep what Meta sent back for the login with this state: the first
    delivery wins. Kept even before the login is registered (the popup can
    outrun it). Returns where the login's page wants people sent back, if known."""
    try:
        store_state(_RESULT, state, json.dumps({"code": code, "error": error}), only_new=True,
                    ttl_seconds=RELAY_TTL_SECONDS)
        return _login(state).get("back")
    except Exception as e:
        logger.warning(f"Could not keep a Meta signup's result: {e}")
        return None


def take(state: str, owner: str) -> Optional[SignupResult]:
    """The login's result, once, and only for whoever registered it. None until it's back."""
    try:
        if _login(state).get("owner") != owner:
            return None
        raw = pop_state(_RESULT, state)
        if raw is None:
            return None
        pop_state(_LOGIN, state)
        found = json.loads(raw)
        return SignupResult(code=found.get("code"), error=found.get("error"))
    except Exception as e:
        logger.warning(f"Could not read a Meta signup's result: {e}")
        return None


def _login(state: str) -> dict:
    raw = peek_state(_LOGIN, state)
    return json.loads(raw) if raw else {}
