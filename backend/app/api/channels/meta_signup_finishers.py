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

The dashboard's one-click logins, finished on the server the moment Meta's
window hands back its code (see services/meta_signup_finish). Each does what
the dashboard's own finish does with a code, through the same helpers.

params (from the page's registration): `reconnect`, the external id of the
account a reconnect must bring back, and `reconnect_name`, what it is called.
"""

from sqlalchemy.orm import Session

from app.api.channels.meta import (
    complete_instagram_login, complete_whatsapp_signup, connect_signup_page, messenger_signup_pages,
)
from app.api.channels.accounts import to_account_out
from app.models.channels import ChannelAccount, ChannelType
from app.models.schemas.channel import (
    EmbeddedSignupRequest, InstagramLoginRequest, MessengerSignupConnectRequest, MessengerSignupRequest,
)
from app.services import meta_signup_relay as relay
from app.services.meta_signup_finish import SignupLogin, register_finisher

PICK_PAGE = "pick_page"


def connected(db: Session, account: ChannelAccount) -> dict:
    """The outcome for a connected account, as the page shows it."""
    return {"status": relay.CONNECTED, "account": to_account_out(db, account).model_dump(mode="json")}


def different_number(name: str) -> str:
    return f"That's a different number, not {name}. Sign in again and choose the same number to reconnect it."


async def finish_whatsapp(db: Session, login: SignupLogin) -> dict:
    """The number Meta's window named, else the one a reconnect brings back,
    else whatever the signup shared (read from Meta)."""
    reconnect = login.params.get("reconnect")
    named = {key: login.session[key] for key in ("waba_id", "phone_number_id") if login.session.get(key)}
    if reconnect and named.get("phone_number_id", reconnect) != reconnect:
        return {"status": relay.FAILED, "error": different_number(login.params.get("reconnect_name") or reconnect)}
    if reconnect and not named:
        named = {"phone_number_id": reconnect}
    account = await complete_whatsapp_signup(db, login.organization, EmbeddedSignupRequest(
        code=login.code, redirect_uri=login.redirect_uri, **named))
    return connected(db, account)


async def finish_instagram(db: Session, login: SignupLogin) -> dict:
    account = await complete_instagram_login(db, login.organization, InstagramLoginRequest(
        code=login.code, redirect_uri=login.redirect_uri or ""))
    return connected(db, account)


async def finish_messenger(db: Session, login: SignupLogin) -> dict:
    """Connect the Page when there is no choice to make, as the dashboard does:
    the one a reconnect names (which only that Page may answer), or the only
    one. Otherwise the page shows the picker."""
    found = await messenger_signup_pages(login.organization, MessengerSignupRequest(
        code=login.code, redirect_uri=login.redirect_uri or ""))
    ids = [page.id for page in found.pages]
    reconnect = login.params.get("reconnect")
    if reconnect and reconnect not in ids:
        if found.unavailable_notice:
            # A missing Page explains itself in the notice, with its own way in; nothing to pick
            return {"status": PICK_PAGE, **found.model_copy(update={"pages": []}).model_dump(mode="json")}
        name = login.params.get("reconnect_name") or reconnect
        return {"status": relay.FAILED,
                "error": f"That login didn't include {name}. Sign in again and select that Page to reconnect it."}
    page_id = reconnect or (ids[0] if len(ids) == 1 and not found.unavailable_notice else None)
    if page_id:
        account = await connect_signup_page(db, login.organization, MessengerSignupConnectRequest(
            signup_token=found.signup_token, page_id=page_id))
        return connected(db, account)
    return {"status": PICK_PAGE, **found.model_dump(mode="json")}


register_finisher(ChannelType.WHATSAPP.value, finish_whatsapp, channel=ChannelType.WHATSAPP.value)
register_finisher(ChannelType.INSTAGRAM.value, finish_instagram, channel=ChannelType.INSTAGRAM.value)
register_finisher(ChannelType.MESSENGER.value, finish_messenger, channel=ChannelType.MESSENGER.value)
