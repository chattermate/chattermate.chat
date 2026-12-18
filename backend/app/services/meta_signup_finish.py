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

Redeem a Meta login's code on the server as soon as both halves are here: the
login the page registered and the code Meta's window delivered (see
services/meta_signup_relay). Whichever lands second starts it, so the code is
never left waiting on a page that may be gone.

Each kind of login is finished by a finisher registered under its name: the
dashboard's channels (api/channels/meta_signup_finishers), and any others an
extension adds. A finisher connects the account and returns the outcome the
page shows; it raises HTTPException with the customer's reason.
"""

import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database import close_session, session_off_loop
from app.models.organization import Organization
from app.services import meta_signup_relay as relay
from app.services.meta_signup_log import signup_failed
from app.services.whatsapp_number_pick import NumberChoice, bind_state

logger = get_logger(__name__)

NOT_CONNECTED = "Could not finish connecting. Please try again."
# Meta tells the page which WhatsApp number it set up just before its window
# hands back the code, so the page's word on it can land just after the code
SESSION_GRACE_SECONDS = 3


@dataclass(frozen=True)
class SignupLogin:
    """What a finisher is handed: the workspace, the code, and what the page registered."""
    organization: Organization
    code: str
    redirect_uri: Optional[str]
    params: dict
    # What Meta's window told the page, if it heard (meta_signup_relay.remember_session)
    session: dict


Finish = Callable[[Session, SignupLogin], Awaitable[dict]]
# Checks the page's own choices as it registers, returning what to keep; raises HTTPException
Prepare = Callable[[Session, Organization, dict], dict]


@dataclass(frozen=True)
class Finisher:
    finish: Finish
    # The channel its logins connect
    channel: str
    prepare: Optional[Prepare] = None
    # Started from the dashboard's connect dialogs; others register their own logins
    dashboard: bool = True


_finishers: dict[str, Finisher] = {}


def register_finisher(name: str, finish: Finish, *, channel: str, prepare: Optional[Prepare] = None,
                      dashboard: bool = True) -> None:
    _finishers[name] = Finisher(finish=finish, channel=channel, prepare=prepare, dashboard=dashboard)


def finisher_for(name: str) -> Optional[Finisher]:
    return _finishers.get(name)


async def finish(state: str) -> None:
    """Redeem the login's code if both halves are here and nobody has yet."""
    login, result = relay.login_for(state), relay.result_for(state)
    # A replayed callback (a link scanner fetching its URL) finds it finished
    if not login or not result or relay.claimed(state) or relay.outcome_for(state):
        return
    if result.get("code") and _awaits_session(login, state):
        await asyncio.sleep(SESSION_GRACE_SECONDS)
    if not relay.claim(state):
        return
    if not result.get("code"):
        # Meta's own words; the window closed without a code
        relay.save_outcome(state, {"status": relay.FAILED, "error": result.get("error") or NOT_CONNECTED})
        return
    relay.save_outcome(state, await _run(state, login, result["code"], relay.session_for(state)))


async def finish_with_token(state: str, token: str) -> bool:
    """Finish a login with a token the server got itself, as though its window
    had come back with a code. False when the login has already heard back
    (from its window, or this) or the token can't be held."""
    if relay.result_for(state) or relay.outcome_for(state):
        return False
    code = relay.hold_token(token)
    if code is None:
        return False
    relay.deliver(state, code, None)
    if (relay.result_for(state) or {}).get("code") != code:
        relay.held_token(code)  # dropped: its window came back meanwhile, and that code finishes it
        return False
    await finish(state)
    return True


def _awaits_session(login: dict, state: str) -> bool:
    """A WhatsApp signup whose number the page hasn't named (yet): it may still,
    and it decides which number connects, and how."""
    finisher = _finishers.get(login.get("finisher") or "")
    return finisher is not None and finisher.channel == "whatsapp" and not relay.session_for(state)


async def _run(state: str, login: dict, code: str, session: dict) -> dict:
    name = login.get("finisher") or ""
    finisher = _finishers.get(name)
    if finisher is None:
        logger.error(f"No finisher {login.get('finisher')!r} for a Meta signup")
        return {"status": relay.FAILED, "error": NOT_CONNECTED}
    db = await session_off_loop()
    try:
        organization = db.get(Organization, UUID(login["organization_id"]))
        if organization is None:
            return {"status": relay.FAILED, "error": NOT_CONNECTED}
        params = login.get("params") or {}
        return await finisher.finish(db, SignupLogin(organization=organization, code=code, session=session,
                                                     redirect_uri=params.get("redirect_uri"), params=params))
    except NumberChoice as choice:
        # The person chooses in the dashboard; the choice ends this login (meta_signup_relay.settle_choice)
        bind_state(choice.pick_id, state)
        return choice.outcome()
    except HTTPException as e:
        await signup_failed(login.get("organization_id"), finisher.channel, f"server:{name}", str(e.detail))
        return {"status": relay.FAILED, "error": str(e.detail)}
    except Exception:
        logger.exception("A Meta signup could not be finished")
        await signup_failed(login.get("organization_id"), finisher.channel, f"server:{name}", "unexpected error")
        return {"status": relay.FAILED, "error": NOT_CONNECTED}
    finally:
        close_session(db)
