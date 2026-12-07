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

What an email inbox's non-secret settings record about its inbound mail:
how it arrives, whether a test has come through, and what went wrong. All
of it lives in channel_accounts.settings, so none of it needs a column.
"""

from datetime import datetime, timezone
from typing import Optional

from app.models.channels import ChannelAccount

# How mail reaches the inbox. Absent: an inbox connected before this setting,
# which receives by webhook.
INBOUND_MODE = "inbound_mode"
MODE_HOSTED = "hosted"
MODE_WEBHOOK = "webhook"
INBOUND_MODES = (MODE_HOSTED, MODE_WEBHOOK)

# The hosted address the shop forwards to (hosted mode)
FORWARD_ADDRESS = "forward_address"
# ISO time the forwarding test came back through
VERIFIED_AT = "inbound_verified_at"
# ISO time any mail last arrived
LAST_INBOUND_AT = "last_inbound_at"
# The pending forwarding test: {"token_hash", "sent_at", "expires_at", "sends": [ISO times]}
CHECK = "check"
# A forwarding confirmation code a mail provider sent: {"code", "provider", "received_at"}
FORWARD_CODE = "forward_code"
# What we noticed about the inbound path (a HINT_* code), cleared once a test passes
HINT = "inbound_hint"

# The mailbox forwards with a rule that rewrites the sender to itself
# (Outlook's "Forward" rule), so customers can't be told apart
HINT_SENDER_REWRITTEN = "sender_rewritten"
# Another organization proved this address first
HINT_ADDRESS_TAKEN = "address_taken"

# Between the customer's address and the thread in an email conversation's key
THREAD_SEPARATOR = "#"

STATE_RECEIVING = "receiving"
STATE_WAITING = "waiting"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def inbound_mode(account: ChannelAccount) -> str:
    return (account.settings or {}).get(INBOUND_MODE) or MODE_WEBHOOK


def forward_address(account: ChannelAccount) -> Optional[str]:
    return (account.settings or {}).get(FORWARD_ADDRESS)


def inbound_state(account: ChannelAccount) -> Optional[str]:
    """Receiving once a test or any mail came through; waiting until then.
    None for inboxes connected before inbound was tracked."""
    settings = account.settings or {}
    if settings.get(VERIFIED_AT) or settings.get(LAST_INBOUND_AT):
        return STATE_RECEIVING
    return STATE_WAITING if settings.get(INBOUND_MODE) else None


def address_of(conversation_key: str) -> str:
    """The customer's address in an email conversation's key. Keys from
    before threads were kept are the bare address."""
    address, separator, _ = conversation_key.rpartition(THREAD_SEPARATOR)
    return address if separator else conversation_key
