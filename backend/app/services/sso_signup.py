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

Signing up with single sign-on.

The community edition doesn't: SSO there signs in team members an admin
added, never anyone new. An installed enterprise module (the hosted product,
where anyone may sign up) takes over a sign-in that found no account to sign
in to, through

    app.enterprise.services.sso_signup.begin_signup(db, provider, identity, carried) -> Response

A sign-in from the signup page (`intent=signup`) hands over when no account
has the address or the provider doesn't vouch for it. One from the login page
hands over only when no account has the address: someone with no account yet
who clicked "Sign in" rather than "Sign up". An unvouched address there may be
a team member's, so it stays refused, like every answer for an existing account.

`carried` is the page's parameters (a Shopify install, a ?redirect=), plus
`sso_from=login` when the sign-in started on the login page, so the signup
page can say why it is signing them up. The response is where the browser goes
next; the callback adds nothing to it but the spent state cookie's removal.
"""

from typing import Callable, Dict, Optional

from app.core.enterprise_hooks import EnterpriseHookBroken, enterprise_hook
from app.core.logger import get_logger
from app.services.sso_providers import SsoError

logger = get_logger(__name__)

SIGNUP_INTENT = "signup"
_HOOK = "app.enterprise.services.sso_signup"
# What linking says to someone with no account yet: none matches the address,
# or the provider doesn't vouch for it (the handler then falls back to an
# emailed code). Anything else is an answer for an existing account.
_NO_ACCOUNT_YET = {"no_account", "email_unverified"}
# From the login page only the first: an unvouched address may be a team
# member's, who is told so rather than offered a second account.
_NO_ACCOUNT_YET_FROM_LOGIN = {"no_account"}
# Tells the signup page the person meant to sign in.
FROM_LOGIN = {"sso_from": "login"}


def _started_on_signup(carried: Dict[str, str]) -> bool:
    return carried.get("intent") == SIGNUP_INTENT


def _signup_answers(carried: Dict[str, str], refused: SsoError) -> bool:
    """Whether signing up is the answer to this refused sign-in."""
    codes = _NO_ACCOUNT_YET if _started_on_signup(carried) else _NO_ACCOUNT_YET_FROM_LOGIN
    return refused.code in codes


def handoff_params(carried: Dict[str, str], page_params: Dict[str, str]) -> Dict[str, str]:
    """The parameters the signup handler gets: the page's own, marked when the
    sign-in started on the login page."""
    return page_params if _started_on_signup(carried) else {**page_params, **FROM_LOGIN}


def signup_handler(carried: Dict[str, str], refused: SsoError) -> Optional[Callable]:
    """The enterprise handler for this refused sign-in, or None when signing
    up isn't the answer to it or nothing installed offers signup."""
    if not _signup_answers(carried, refused):
        return None
    try:
        return enterprise_hook(_HOOK, "begin_signup")
    except EnterpriseHookBroken as e:
        # Fails open into what the community edition does anyway: no signup.
        logger.error(f"SSO signup is unavailable: {e}")
        return None
