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

Why Meta won't let a connected WhatsApp number send, and what the business
has to do about it in its own Meta account.

Meta reports the cause as a numbered error: on the number's health_status
(each blocking entity lists its errors) and on failed delivery receipts. This
module is the one place a code becomes plain advice; the dashboard, the inbox
and any email all show what it returns.
"""

from dataclasses import dataclass, field, replace
from typing import Any, Dict, Optional, Tuple

# The public guide every piece of advice links to
HELP_URL = "https://docs.chattermate.chat/features/channels/whatsapp-replies-not-delivered"

# Said with every piece of advice: the fix is in the business's Meta account
META_SIDE = "This is a setting in your Meta account, not a ChatterMate issue."

BILLING_URL = "https://business.facebook.com/billing_hub/accounts"
SUPPORT_HOME_URL = "https://business.facebook.com/business-support-home"
WHATSAPP_MANAGER_URL = "https://business.facebook.com/wa/manage/home/"

# Where Meta lists a developer's apps; each has its test recipients under
# WhatsApp, then API Setup
META_APPS_URL = "https://developers.facebook.com/apps/"

# The code a "locked" receipt carries. It says nothing about why, so its
# advice depends on whether the health check found the cause.
ACCOUNT_LOCKED = "131031"

# A reply to a customer who isn't on a test number's list. The number isn't
# blocked: it was never able to reach them.
TEST_NUMBER_RECIPIENT = "131030"


@dataclass(frozen=True)
class Advice:
    """What the business sees: a headline, numbered steps and notes."""
    title: str
    steps: Tuple[str, ...]
    action_label: str
    action_url: str
    notes: Tuple[str, ...] = ()
    # The fix ends with reconnecting the number in ChatterMate
    reconnect: bool = False
    # Whose side the fix is on
    meta_side: str = META_SIDE


_ADD_A_CARD = Advice(
    title="Meta needs a payment method on your WhatsApp account",
    steps=(
        "Open business.facebook.com and sign in as an admin of this WhatsApp number.",
        "Go to Billing and payments, then Accounts.",
        "Choose the WhatsApp Business account for this number.",
        "Under Payment methods, add a card.",
    ),
    notes=(
        "Replies to chats your customers start are free, but Meta still requires a card.",
        "Meta can take a few hours, up to about a day, to unblock the number.",
    ),
    action_label="Open Meta billing",
    action_url=BILLING_URL,
)

_REQUEST_REVIEW = Advice(
    title="Meta has locked your WhatsApp Business account",
    steps=(
        "Open business.facebook.com and go to Business Support Home.",
        "Open Account quality.",
        "Choose this WhatsApp Business account and click Request review.",
    ),
    notes=("Replies start working again once Meta lifts the lock.",),
    action_label="Open Business Support Home",
    action_url=SUPPORT_HOME_URL,
)

# A lock whose cause the health check couldn't see: a missing card is the
# usual one, so check that first
_CHECK_CARD_THEN_REVIEW = Advice(
    title="Meta has locked your WhatsApp Business account",
    steps=(
        "Open business.facebook.com, go to Billing and payments, then Accounts.",
        "Choose the WhatsApp Business account for this number and make sure it has a card under Payment methods.",
        "If it already has one, go to Business Support Home, open Account quality, choose this account and click Request review.",
    ),
    notes=("Meta can take a few hours, up to about a day, to unblock the number.",),
    action_label="Open Meta billing",
    action_url=BILLING_URL,
)

_REGISTER_AGAIN = Advice(
    title="This number isn't registered with WhatsApp",
    steps=(
        "In ChatterMate, go to Settings, Integrations, then Manage on the WhatsApp card.",
        "Click Reconnect for this number and choose the same number again.",
    ),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
    reconnect=True,
)

_RESET_PIN = Advice(
    title="The number's two-step verification PIN doesn't match",
    steps=(
        "Open WhatsApp Manager and go to Phone numbers.",
        "Choose this number, open Two-step verification and turn it off.",
        "In ChatterMate, reconnect the number from Settings, Integrations, and choose the same number.",
    ),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
    reconnect=True,
)

_TEST_NUMBER = Advice(
    title="This is a Meta test number, so it can't message your customers",
    steps=(
        "Go to Settings, Integrations, then Manage on the WhatsApp card.",
        "Click Add number and connect your own WhatsApp number.",
    ),
    notes=(
        "Just testing? On developers.facebook.com, open your app, go to WhatsApp, then API Setup, "
        "and add the phone number under To (5 numbers at most).",
    ),
    action_label="Open Meta test list",
    action_url=META_APPS_URL,
    meta_side="This is how Meta's test numbers work, not a ChatterMate issue.",
)

_GRANT_PERMISSIONS = Advice(
    title="Meta says ChatterMate can't send from this number",
    steps=(
        "In ChatterMate, go to Settings, Integrations, then Manage on the WhatsApp card.",
        "Click Reconnect and allow every permission Meta asks for.",
        "If you connected your own Meta app, check its system user has full control of this WhatsApp Business account.",
    ),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
    reconnect=True,
)

_POLICY_RESTRICTED = Advice(
    title="Meta has restricted this number for a policy issue",
    steps=(
        "Open WhatsApp Manager on business.facebook.com.",
        "Read the alert on this number or its WhatsApp Business account.",
        "Fix what it names, or request a review from Business Support Home.",
    ),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
)

_SPAM_LIMITED = Advice(
    title="Meta limited this number because customers blocked or reported it",
    steps=(
        "Open WhatsApp Manager and check the number's quality rating.",
        "Send fewer messages people didn't ask for, and make templates clearly useful.",
    ),
    notes=("The limit lifts as the quality rating improves.",),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
)

GENERIC = Advice(
    title="Meta is blocking messages from this number",
    steps=(
        "Open WhatsApp Manager on business.facebook.com.",
        "Check the alerts on this number and its WhatsApp Business account.",
        "Fix what Meta lists there.",
    ),
    action_label="Open WhatsApp Manager",
    action_url=WHATSAPP_MANAGER_URL,
)

# Meta error code -> advice for a number that cannot send
ADVICE: Dict[str, Advice] = {
    "141006": _ADD_A_CARD,       # payment method error on the WhatsApp Business account
    "131042": _ADD_A_CARD,       # business eligibility: payment issue
    ACCOUNT_LOCKED: _CHECK_CARD_THEN_REVIEW,
    "133010": _REGISTER_AGAIN,   # number not registered for Cloud API
    "133005": _RESET_PIN,        # two-step verification PIN mismatch
    TEST_NUMBER_RECIPIENT: _TEST_NUMBER,  # recipient not on a test number's allowed list
    "10": _GRANT_PERMISSIONS,    # permission denied
    "200": _GRANT_PERMISSIONS,
    "131005": _GRANT_PERMISSIONS,  # access denied
    "368": _POLICY_RESTRICTED,   # temporarily blocked for policy violations
    "131048": _SPAM_LIMITED,     # spam rate limit
}

# Codes that limit a number without blocking replies -> the note shown beside
# the advice. Anything else LIMITED (calling, SIP) isn't about replies.
LIMIT_NOTES: Dict[str, str] = {
    "141010": "Your Meta business isn't verified. That only limits starting new chats, not replies.",
}


@dataclass(frozen=True)
class SendProblem:
    """Why Meta won't let a number send, as stored on the account."""
    error: str                              # Meta's own words
    code: Optional[str] = None              # the code the advice is chosen by
    limits: Tuple[str, ...] = field(default=())  # LIMIT_NOTES codes also present
    # True when Meta's health check showed nothing wrong: a lock it can't
    # explain, which only a review clears
    health_ok: bool = False

    def to_setting(self) -> Dict[str, Any]:
        return {"error": self.error, "code": self.code,
                "limits": list(self.limits), "health_ok": self.health_ok}

    @classmethod
    def from_setting(cls, value: Any) -> Optional["SendProblem"]:
        if not isinstance(value, dict) or not value.get("error"):
            return None
        return cls(error=str(value["error"]), code=value.get("code"),
                   limits=tuple(value.get("limits") or ()),
                   health_ok=bool(value.get("health_ok")))


def advice_for(problem: SendProblem) -> Advice:
    """The advice for a stored problem, with any limit notes added."""
    if problem.code == ACCOUNT_LOCKED and problem.health_ok:
        advice = _REQUEST_REVIEW
    else:
        advice = ADVICE.get(problem.code or "", GENERIC)
    extra = tuple(LIMIT_NOTES[code] for code in problem.limits if code in LIMIT_NOTES)
    if not extra:
        return advice
    return replace(advice, notes=advice.notes + extra)


def _health_errors(health: Optional[dict]):
    """(entity state, code, description) for every error on every entity."""
    if not isinstance(health, dict):
        return
    for entity in health.get("entities") or []:
        for error in entity.get("errors") or []:
            code = error.get("error_code")
            yield (entity.get("can_send_message"), str(code) if code is not None else None,
                   error.get("error_description"))


def health_limits(health: Optional[dict]) -> Tuple[str, ...]:
    """The LIMIT_NOTES codes on a health_status, in order, once each."""
    codes = [code for state, code, _ in _health_errors(health)
             if state != "BLOCKED" and code in LIMIT_NOTES]
    return tuple(dict.fromkeys(codes))


def problem_from_health(health: Optional[dict]) -> Optional[SendProblem]:
    """The problem a number's health_status describes, or None when it can
    send (AVAILABLE or only LIMITED) or the status is missing.

    Each entity (the number, its WhatsApp Business Account, the business)
    lists its own errors; the first blocking error with advice decides it."""
    if not isinstance(health, dict) or health.get("can_send_message") != "BLOCKED":
        return None
    blocking = [(code, description) for state, code, description in _health_errors(health)
                if state == "BLOCKED"]
    known = [code for code, _ in blocking if code in ADVICE]
    code = known[0] if known else next((c for c, _ in blocking if c), None)
    reasons = " ".join(description for _, description in blocking if description)
    return SendProblem(error=reasons or f"{GENERIC.title}.", code=code, limits=health_limits(health))


def health_says_available(health: Optional[dict]) -> bool:
    """Meta's health check shows nothing blocking the number."""
    return isinstance(health, dict) and health.get("can_send_message") in ("AVAILABLE", "LIMITED")


def graph_error_code(data: Any) -> Optional[str]:
    """The numeric code on a Graph error body, as a string."""
    error = data.get("error") if isinstance(data, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return str(code) if code is not None else None
