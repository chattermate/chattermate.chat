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

NO_ACCOUNT = "Meta didn't share a WhatsApp Business Account with us. Run the setup again and finish every step."
NO_NUMBER = "Meta didn't give us a number. Run the setup again and press Finish on the last screen."
# Several new numbers, none named: only Meta's message in the browser names one
WHICH_NUMBER = ("This WhatsApp Business Account has more than one new number. "
                "Connect it from a computer to choose which one, or contact support.")
NOT_ON_ACCOUNT = "That number is not on this WhatsApp Business Account"

AccountNumber = tuple[str, dict]


async def signup_numbers(waba_id: str, access_token: str) -> list[dict]:
    """The numbers on a WhatsApp Business Account, as its signup's token sees them."""
    ok, data = await graph_get(f"{waba_id}/phone_numbers", access_token,
                               params={"fields": "id,display_phone_number,verified_name"})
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
    Otherwise numbers already `connected` are set aside, and with several left
    nothing is guessed, or the AI could answer on the wrong one."""
    if phone_number_id:
        named = [pair for pair in found if str(pair[1].get("id")) == phone_number_id]
        if not named:
            raise HTTPException(status_code=400, detail=NOT_ON_ACCOUNT)
        return named[0]
    if not found:
        raise HTTPException(status_code=400, detail=NO_NUMBER)
    if len(found) > 1:
        found = [pair for pair in found if not connected(pair[1])]
    if len(found) != 1:
        raise HTTPException(status_code=400, detail=WHICH_NUMBER)
    return found[0]
