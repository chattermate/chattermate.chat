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

Which WhatsApp number an Embedded Signup set up.

Meta's popup normally tells the browser, in a message naming the WhatsApp
Business Account and the number. That message only reaches a dashboard that is
still open and still the popup's opener, which on phones it often isn't: the
browser reloads the dashboard while Facebook or the WhatsApp app is in front,
or Facebook's page cuts the popup off from the page that opened it. So the ids
are optional. Without them, the signup's own token says which accounts it was
granted, and their numbers are read from Meta.
"""

from typing import Callable, Optional

from fastapi import HTTPException

from app.channels.meta_base import debug_token, granted_target_ids, graph_detail, graph_get

# The grant that names the WhatsApp Business Accounts a signup shared with us
WABA_GRANT_SCOPE = "whatsapp_business_management"

NO_ACCOUNT = ("Meta didn't share a WhatsApp Business Account with us. Run the setup again, keep your "
              "WhatsApp Business Account ticked and finish every step.")
NO_NUMBER = "Meta didn't give us a number. Run the setup again and press Finish on the last screen."
NOT_ON_ACCOUNT = "That number is not on this WhatsApp Business Account"
# What the picker shows of each number, and whether Meta has verified it
NUMBER_FIELDS = "id,display_phone_number,verified_name,code_verification_status,name_status"
# A number Meta never verified can't be registered: it is left over, not the one just set up
UNVERIFIED = "NOT_VERIFIED"

AccountNumber = tuple[str, dict]


class SeveralNumbers(Exception):
    """The signup can be for more than one number: the person chooses (services/whatsapp_number_pick)."""

    def __init__(self, found: list[AccountNumber]):
        super().__init__(f"{len(found)} numbers to choose from")
        self.found = found


def verified(number: dict) -> bool:
    """Whether Meta verified the number (an old verification shows as EXPIRED, and still counts)."""
    return str(number.get("code_verification_status") or "").upper() != UNVERIFIED


async def signup_numbers(waba_id: str, access_token: str) -> list[dict]:
    """The numbers on a WhatsApp Business Account, as its signup's token sees them."""
    ok, data = await graph_get(f"{waba_id}/phone_numbers", access_token,
                               params={"fields": NUMBER_FIELDS})
    if not ok:
        raise HTTPException(
            status_code=400,
            detail=graph_detail(data, "Could not read that WhatsApp Business Account"))

    numbers = data.get("data")
    if not isinstance(numbers, list):
        raise HTTPException(status_code=400, detail="Unexpected response from Meta")
    return numbers


async def signup_waba_ids(access_token: str) -> list[str]:
    """The WhatsApp Business Accounts this signup shared, read from its token."""
    ok, info = await debug_token(access_token)
    if not ok:
        raise HTTPException(status_code=400,
                            detail=graph_detail(info, "Could not read what this signup shared"))
    ids = granted_target_ids(info, WABA_GRANT_SCOPE)
    if not ids:
        raise HTTPException(status_code=400, detail=NO_ACCOUNT)
    return ids


async def signup_account_numbers(access_token: str, waba_id: Optional[str]) -> list[AccountNumber]:
    """Every (account id, number) the signup can see: on the account the
    browser named, or else on each account the signup's token was granted.

    A named account is still read with the token, so an id the browser made up
    fails here instead of connecting a number the signup never owned."""
    waba_ids = [waba_id] if waba_id else await signup_waba_ids(access_token)
    return [(account, number) for account in waba_ids
            for number in await signup_numbers(account, access_token)]


def pick_signup_number(found: list[AccountNumber], phone_number_id: Optional[str],
                       connected: Callable[[dict], bool]) -> AccountNumber:
    """The one number this signup is for. A named number must be among them.
    Otherwise the one number not yet `connected` (to any workspace) and verified is it. With no
    such single number nothing is guessed, or the AI could answer on the wrong
    one: SeveralNumbers lets the person choose (every number already connected
    is a reconnect, and theirs to choose too)."""
    if phone_number_id:
        named = [pair for pair in found if str(pair[1].get("id")) == phone_number_id]
        if not named:
            raise HTTPException(status_code=400, detail=NOT_ON_ACCOUNT)
        return named[0]
    if not found:
        raise HTTPException(status_code=400, detail=NO_NUMBER)
    if len(found) == 1:
        return found[0]
    new = [pair for pair in found if verified(pair[1]) and not connected(pair[1])]
    if len(new) == 1:
        return new[0]
    raise SeveralNumbers(found)
