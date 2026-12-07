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

An email inbox's inbound path and sender, as the setup screen and CLI show it.
"""

from email.utils import formataddr
from typing import Optional

from app.channels.email import account_smtp_credentials, smtp_config
from app.channels.email_gmail_confirm import current_forward_code
from app.channels.email_hosting import hosting
from app.channels.email_state import (
    CHECK, HINT, LAST_INBOUND_AT, MODE_HOSTED, VERIFIED_AT,
    forward_address, inbound_mode, inbound_state, parse_iso,
)
from app.models.channels import ChannelAccount
from app.models.schemas.channel import EmailCheckOut, EmailForwardCodeOut, EmailStatusOut

SEND_SMTP = "smtp"
SEND_HOSTED = "hosted"
SEND_PLATFORM = "platform"


def email_status(account: ChannelAccount, webhook_url: Optional[str]) -> EmailStatusOut:
    """`webhook_url` embeds the inbox's secret: pass it to org admins only."""
    settings = account.settings or {}
    mode = inbound_mode(account)
    cfg = smtp_config(account)
    check = settings.get(CHECK) or {}
    code = current_forward_code(account)
    return EmailStatusOut(
        inbound_mode=mode,
        forward_address=forward_address(account),
        webhook_url=webhook_url if mode != MODE_HOSTED else None,
        state=inbound_state(account),
        verified_at=parse_iso(settings.get(VERIFIED_AT)),
        last_inbound_at=parse_iso(settings.get(LAST_INBOUND_AT)),
        address_verified=bool(account.address_verified),
        check=EmailCheckOut(sent_at=parse_iso(check.get("sent_at")),
                            expires_at=parse_iso(check.get("expires_at"))) if check.get("token_hash") else None,
        forward_code=EmailForwardCodeOut(code=code.get("code"), confirm_url=code.get("confirm_url"),
                                         confirmed_at=parse_iso(code.get("confirmed_at")),
                                         message=code.get("message"), provider=code["provider"],
                                         received_at=parse_iso(code["received_at"])) if code else None,
        send_mode=_send_mode(account, cfg),
        from_address=formataddr((cfg.get("from_name"), cfg["from_email"])) if cfg.get("from_name") else cfg["from_email"],
        reply_to=cfg.get("reply_to"),
        hint=settings.get(HINT),
        hosting_available=hosting() is not None,
    )


def _send_mode(account: ChannelAccount, cfg: dict) -> str:
    if account_smtp_credentials(account).get("smtp_host"):
        return SEND_SMTP
    if forward_address(account) and cfg["from_email"] == forward_address(account):
        return SEND_HOSTED
    return SEND_PLATFORM
