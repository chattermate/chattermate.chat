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

"Which number?" for a WhatsApp signup that can be for several numbers.

On a phone Meta's window rarely tells the page which number was set up, and
the signup's token may reach several (more than one WhatsApp Business Account,
or old numbers on it). Rather than guess, the server keeps the signup's token
and its numbers here, encrypted and bound to the workspace, under a random
pick id that lasts as long as the signup's code would. The page gets the pick
id and what each number shows, never the token. The person's choice must be
one of those numbers; it is taken once, and a repeat of the same choice once
it is connected changes nothing.

How a picked number is connected depends on the way in (the ordinary signup,
a number kept on the WhatsApp Business app, the Shopify app): each registers
a connector under its name.
"""

import json
import uuid
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.channels.whatsapp_signup_assets import AccountNumber, verified
from app.channels.meta_base import graph_get
from app.core.logger import get_logger
from app.core.oauth_state import peek_state, pop_state, store_state
from app.core.security import decrypt_api_key, encrypt_api_key
from app.models.channels import ChannelAccount, ChannelType
from app.models.organization import Organization
from app.repositories.channels import ChannelAccountRepository

logger = get_logger(__name__)

# The outcome a server-finished signup ends on while the person chooses
PICK_NUMBER = "pick_number"
# As long as the signup's code lives (meta.SIGNUP_TOKEN_TTL_SECONDS): a stale choice runs the setup again
PICK_TTL_SECONDS = 10 * 60

EXPIRED = "That choice has expired. Run the setup again."
NOT_OFFERED = "That number wasn't part of this signup. Run the setup again."
USED = "That choice was already used. Run the setup again to connect another number."
UNVERIFIED = "Meta hasn't verified that number yet. Verify it in Meta, then run the setup again."
CONNECTING = "That number is still being connected. Check again in a moment."

# How each number looks in the picker
READY = "ready"
CONNECTED = "connected"
ELSEWHERE = "elsewhere"
NOT_VERIFIED = "not_verified"

_PICK = "wa_number_pick"
_USED = "wa_number_pick_used"
_STATE = "wa_number_pick_state"

# Connects the picked number: (db, workspace, signup token, WhatsApp Business Account id, number, params)
Connect = Callable[[Session, Organization, str, str, dict, dict], Awaitable[ChannelAccount]]
_connectors: dict[str, tuple[Connect, bool]] = {}


def register_connector(name: str, connect: Connect, *, dashboard: bool = True) -> None:
    """`dashboard`: its numbers are picked in the dashboard's connect dialog (else by their own caller)."""
    _connectors[name] = (connect, dashboard)


class NumberChoice(HTTPException):
    """The person chooses the number: what an endpoint answers (409) and a
    server-finished signup ends on (PICK_NUMBER), with what the picker shows."""

    def __init__(self, pick_id: str, numbers: list[dict]):
        super().__init__(status_code=409, detail={PICK_NUMBER: {"pick_id": pick_id, "numbers": numbers}})
        self.pick_id = pick_id
        self.numbers = numbers

    def outcome(self) -> dict:
        return {"status": PICK_NUMBER, "pick_id": self.pick_id, "numbers": self.numbers}


@dataclass(frozen=True)
class Taken:
    account: ChannelAccount
    connector: str
    params: dict
    # The server-finished signup it ends, if it came from one
    state: Optional[str]


async def offer(db: Session, organization: Organization, token: str, found: list[AccountNumber], *,
                connector: str, params: Optional[dict] = None) -> NumberChoice:
    """Keep the signup's numbers for the person to choose from, and say what to show."""
    pick_id = str(uuid.uuid4())
    payload = {"org": str(organization.id), "token": token, "connector": connector,
               "params": params or {}, "found": [[waba, number] for waba, number in found]}
    if not store_state(_PICK, pick_id, encrypt_api_key(json.dumps(payload)), only_new=True,
                       ttl_seconds=PICK_TTL_SECONDS):
        raise HTTPException(status_code=503, detail="Could not keep your numbers. Please try again.")
    names = await _account_names(token, {waba for waba, _ in found})
    numbers = [_shown(db, organization, waba, names.get(waba), number) for waba, number in found]
    logger.info(f"Offered {len(numbers)} WhatsApp numbers to choose from to org {organization.id} ({connector})")
    return NumberChoice(pick_id, numbers)


def bind_state(pick_id: str, state: str) -> None:
    """The server-finished signup this choice ends, so the page's other views see it connected."""
    store_state(_STATE, pick_id, state, only_new=True, ttl_seconds=PICK_TTL_SECONDS)


async def take(db: Session, organization: Organization, pick_id: str, phone_number_id: str, *,
               connector: Optional[str] = None, params: Optional[dict] = None) -> Taken:
    """Connect the chosen number, once. `connector`: the only way in this
    caller finishes (a store's), with `params` its signup must have been
    offered with (the store); else any of the dashboard's. Raises
    HTTPException with the person's reason."""
    payload = _open(pick_id, organization)
    kept = payload.get("connector")
    found_connector = _connectors.get(kept or "")
    if found_connector is None or (kept != connector if connector else not found_connector[1]):
        raise HTTPException(status_code=400, detail=EXPIRED)
    if any((payload.get("params") or {}).get(key) != value for key, value in (params or {}).items()):
        raise HTTPException(status_code=400, detail=EXPIRED)
    connect = found_connector[0]
    chosen = next(((waba, number) for waba, number in payload.get("found") or []
                   if str(number.get("id")) == phone_number_id), None)
    if chosen is None:
        raise HTTPException(status_code=400, detail=NOT_OFFERED)
    waba_id, number = chosen
    if not verified(number):
        raise HTTPException(status_code=400, detail=UNVERIFIED)
    params = payload.get("params") or {}
    state = peek_state(_STATE, pick_id)
    if not store_state(_USED, pick_id, phone_number_id, only_new=True, ttl_seconds=PICK_TTL_SECONDS):
        return Taken(_already_connected(db, organization, pick_id, phone_number_id), kept, params, state)
    try:
        account = await connect(db, organization, payload["token"], waba_id, number, params)
    except Exception:
        # Not connected: the same choice may be tried again
        pop_state(_USED, pick_id)
        raise
    return Taken(account, kept, params, state)


def _open(pick_id: str, organization: Organization) -> dict:
    """The kept choice, or EXPIRED: one message for forged, expired and another workspace's."""
    raw = peek_state(_PICK, pick_id)
    try:
        payload = json.loads(decrypt_api_key(raw)) if raw else None
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or payload.get("org") != str(organization.id):
        raise HTTPException(status_code=400, detail=EXPIRED)
    return payload


def _already_connected(db: Session, organization: Organization, pick_id: str, phone_number_id: str) -> ChannelAccount:
    """A repeat of the choice (a second tab, a double tap) once it is connected changes nothing."""
    if peek_state(_USED, pick_id) != phone_number_id:
        raise HTTPException(status_code=409, detail=USED)
    account = ChannelAccountRepository(db).get_by_external_id(ChannelType.WHATSAPP.value, phone_number_id)
    if account is None or account.organization_id != organization.id:
        # Taken by another view of the same signup, still connecting it
        raise HTTPException(status_code=409, detail=CONNECTING)
    return account


def _shown(db: Session, organization: Organization, waba_id: str, account_name: Optional[str], number: dict) -> dict:
    """What the picker shows of a number: nothing secret."""
    connected = ChannelAccountRepository(db).get_by_external_id(ChannelType.WHATSAPP.value, str(number.get("id")))
    if not verified(number):
        status = NOT_VERIFIED
    elif connected is None:
        status = READY
    else:
        status = CONNECTED if connected.organization_id == organization.id else ELSEWHERE
    return {
        "id": str(number.get("id")),
        "number": number.get("display_phone_number") or "",
        "name": number.get("verified_name") or "",
        "account": account_name or "",
        "status": status,
        "name_in_review": str(number.get("name_status") or "").upper() in {"PENDING_REVIEW", "IN_REVIEW"},
    }


async def _account_names(token: str, waba_ids: set[str]) -> dict[str, str]:
    """Each WhatsApp Business Account's name, to tell their numbers apart. Best effort."""
    names: dict[str, str] = {}
    for waba_id in waba_ids:
        ok, data = await graph_get(waba_id, token, params={"fields": "name"})
        if ok and data.get("name"):
            names[waba_id] = str(data["name"])
    return names
