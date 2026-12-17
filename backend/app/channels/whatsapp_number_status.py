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

What a connected WhatsApp number can actually do, from the fields Meta keeps
on it: a test number that only reaches the 5 numbers added in Meta, a display
name still in review, a low quality rating, or ready to reply. The account
card shows the one line this returns, so nobody finds out from failed replies.
"""

import re
from dataclasses import dataclass
from typing import Optional, Tuple

from app.channels.whatsapp_send_problems import LIMIT_NOTES, health_limits

# Fields read from the phone number node
STATUS_FIELDS = ("display_phone_number,verified_name,code_verification_status,quality_rating,"
                 "name_status,messaging_limit_tier,account_mode,health_status")
# The ones every Graph version has, for when Meta refuses one of the above
BASIC_FIELDS = "display_phone_number,verified_name,quality_rating,health_status"
# What is kept on the account (health_status is kept as Meta sent it)
KEPT_FIELDS = tuple(STATUS_FIELDS.split(","))

# States, for the card's colour and the CLI
READY = "ready"
TEST = "test"
PENDING = "pending"
LIMITED = "limited"
BLOCKED = "blocked"

# Meta's test numbers are all +1 555 numbers
_TEST_PREFIX = "1555"

TIER_LIMITS = {
    "TIER_50": "50", "TIER_250": "250", "TIER_1K": "1,000", "TIER_10K": "10,000",
    "TIER_100K": "100,000",
}


@dataclass(frozen=True)
class NumberStatus:
    """One line for the card, and the smaller facts under it."""
    state: str
    headline: str
    details: Tuple[str, ...] = ()


def is_test_number(fields: dict) -> bool:
    """Meta's sandbox number: SANDBOX mode, or a +1 555 number."""
    if str(fields.get("account_mode") or "").upper() == "SANDBOX":
        return True
    digits = re.sub(r"\D", "", str(fields.get("display_phone_number") or ""))
    return digits.startswith(_TEST_PREFIX)


def _details(fields: dict) -> Tuple[str, ...]:
    details = []
    tier = TIER_LIMITS.get(str(fields.get("messaging_limit_tier") or "").upper())
    if tier:
        details.append(f"Can start chats with up to {tier} customers a day.")
    elif str(fields.get("messaging_limit_tier") or "").upper() == "TIER_UNLIMITED":
        details.append("Can start chats with any number of customers.")
    quality = str(fields.get("quality_rating") or "").upper()
    if quality == "YELLOW":
        details.append("Quality rating: medium. Customers have blocked or reported some messages.")
    details.extend(LIMIT_NOTES[code] for code in health_limits(fields.get("health_status")))
    return tuple(details)


def number_status(fields: Optional[dict]) -> Optional[NumberStatus]:
    """The status line for a number's stored Graph fields; None before any
    were read."""
    if not isinstance(fields, dict) or not fields:
        return None
    health = fields.get("health_status") if isinstance(fields.get("health_status"), dict) else {}
    name_status = str(fields.get("name_status") or "").upper()
    quality = str(fields.get("quality_rating") or "").upper()
    details = _details(fields)

    if health.get("can_send_message") == "BLOCKED":
        return NumberStatus(BLOCKED, "Blocked by Meta: replies fail until it's fixed in your Meta account", details)
    if is_test_number(fields):
        return NumberStatus(TEST, "Test number: can only message up to 5 numbers you add in Meta", (
            "Connect your own WhatsApp number to reply to every customer.",
            "Just testing? On developers.facebook.com, open your app, go to WhatsApp, then API Setup, and add numbers under To.",
        ))
    # Meta marks long-verified numbers EXPIRED too: it matters only while Meta
    # doesn't also say the number can send (CoachIQ's, 17 Dec 2026, could)
    if (str(fields.get("code_verification_status") or "").upper() == "EXPIRED"
            and health.get("can_send_message") != "AVAILABLE"):
        return NumberStatus(PENDING, "Number verification expired: verify it again in WhatsApp Manager", details)
    if name_status == "DECLINED":
        return NumberStatus(LIMITED, "Display name rejected: change it in WhatsApp Manager", details)
    if name_status == "PENDING_REVIEW":
        return NumberStatus(PENDING, "Display name pending review: replies work, and customers see your number until Meta approves it", details)
    if quality == "RED":
        return NumberStatus(LIMITED, "Low quality rating: Meta may limit this number if customers keep blocking it", details)
    return NumberStatus(READY, "Ready: can reply to customers. Starting chats needs an approved template and a payment method in Meta", details)


def kept_fields(data: dict) -> dict:
    """The status fields from a Graph response, for storing on the account."""
    return {key: data[key] for key in KEPT_FIELDS if data.get(key) is not None}
