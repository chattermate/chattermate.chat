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

Why one message didn't reach the customer, in plain words, with the fix.

Every failed send (an AI reply, a teammate's reply, a template, a delivery
receipt that came back failed) ends up here: Meta's numbered error, or one of
our own reasons (a closed 24-hour window), becomes the line the inbox shows
under the message. Some reasons are about the message or the customer; others
are about the sending number and will fail every reply until the business
fixes them (whatsapp_send_problems has the full steps for those).
"""

import re
from dataclasses import asdict, dataclass
from typing import Dict, Optional, Union

from app.channels.whatsapp_send_problems import (
    ADVICE as NUMBER_ADVICE, HELP_URL, META_APPS_URL, TEST_NUMBER_RECIPIENT,
)

# Where a failed message keeps its advice (chat_history.attributes)
DELIVERY_ADVICE_ATTRIBUTE = "delivery_advice"

# Who has to act: the message/customer, or the sending number/account
MESSAGE = "message"
NUMBER = "number"

# Our own reasons, stored when we never got as far as the platform
WINDOW_EXPIRED = "window_expired"
ACCOUNT_INACTIVE = "account_inactive"

# Our own page, opened at connecting a WhatsApp number
CONNECT_NUMBER_PATH = "/settings/integrations?connect=whatsapp"
INTEGRATIONS_PATH = "/settings/integrations"
WHATSAPP_MANAGER_URL = "https://business.facebook.com/wa/manage/home/"
TEMPLATES_URL = "https://business.facebook.com/wa/manage/message-templates/"

# Meta puts its code in the text of a refused send: "(#131030) Recipient
# phone number not in allowed list"
_CODE_IN_TEXT = re.compile(r"^\s*\(#(\d+)\)\s*")

# Where a Page's admin picks which app answers its conversations (a linked
# Instagram account's too)
CONVERSATION_ROUTING_URL = "https://www.facebook.com/settings?tab=msgr_conversation_routing"

_OUTSIDE_WINDOW = "outside of allowed window"
# Meta's token error when whoever connected the Page lost their role on it
_PAGE_ROLE_LOST = "administrator, editor, or moderator of the page"

# Generic words we store when there is no platform text to show
_NO_TEXT = frozenset({"failed", "send_failed", "unknown_channel", "no_channel_conversation"})


@dataclass(frozen=True)
class FailureAdvice:
    """What the inbox shows under a message that didn't arrive."""
    reason: str                 # what happened, in plain words
    fix: str                    # what to do about it
    scope: str = MESSAGE        # MESSAGE or NUMBER
    code: Optional[str] = None  # the platform's code, when it gave one
    help_url: str = HELP_URL    # "" when there is no page to link
    help_label: str = "How to fix"
    action_label: Optional[str] = None
    action_url: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def _advice(reason: str, fix: str, scope: str = MESSAGE, **link: str) -> FailureAdvice:
    return FailureAdvice(reason=reason, fix=fix, scope=scope, **link)


# The link under a reply that fails until the account is reconnected
_RECONNECT = {"action_label": "Reconnect", "action_url": INTEGRATIONS_PATH, "help_url": ""}

TEST_NUMBER = _advice(
    "This is a Meta test number, so it can't message your customers.",
    "Connect your own WhatsApp number to reply to everyone. Just testing? "
    "Add the customer's number to your test list in Meta (5 numbers at most).",
    NUMBER, action_label="Connect your number", action_url=CONNECT_NUMBER_PATH,
    help_label="Open Meta test list", help_url=META_APPS_URL)

WINDOW_CLOSED_TEMPLATE = _advice(
    "More than 24 hours have passed since the customer's last message, so WhatsApp only allows a template now.",
    "Send an approved template to reopen the chat.")

WINDOW_CLOSED = _advice(
    "More than 24 hours have passed since the customer's last message.",
    "Meta only allows replies within 24 hours. The chat opens again when the customer writes.")

TOKEN_EXPIRED = _advice(
    "Meta stopped accepting this account's access.",
    "Reconnect it in Settings, Integrations.", NUMBER, **_RECONNECT)

PAGE_ROLE_LOST = _advice(
    "The Facebook account that connected this Page can't manage it anymore.",
    "Ask a Page admin to reconnect it in Settings, Integrations. If the Page requires "
    "two-factor authentication, they need it turned on in Facebook.", NUMBER, **_RECONNECT)

ACCESS_LOST = _advice(
    "This channel stopped accepting ChatterMate's access.",
    "Reconnect it in Settings, Integrations.", NUMBER, **_RECONNECT)

NO_PERMISSION = _advice(
    "Meta says ChatterMate doesn't have permission to send from this account.",
    "Reconnect it in Settings, Integrations and allow every permission Meta asks for.", NUMBER)

POLICY_BLOCKED = _advice(
    "Meta has temporarily restricted this account for a policy issue.",
    "Check the alerts in WhatsApp Manager. Sending resumes when Meta lifts the restriction.",
    NUMBER, action_label="Open WhatsApp Manager", action_url=WHATSAPP_MANAGER_URL)

SPAM_LIMITED = _advice(
    "Meta limited this number because customers blocked or reported its messages.",
    "Check the number's quality rating in WhatsApp Manager and send fewer unsolicited messages.",
    NUMBER, action_label="Open WhatsApp Manager", action_url=WHATSAPP_MANAGER_URL)

UNDELIVERABLE = _advice(
    "WhatsApp couldn't deliver to this customer.",
    "The number may not use WhatsApp, may run an old app version, or may not have accepted "
    "WhatsApp's latest terms. Check the number with the customer.")

ECOSYSTEM_LIMIT = _advice(
    "Meta held back this marketing message so the customer doesn't get too many from businesses.",
    "Don't resend it straight away. Try again in a day or two.")

THROUGHPUT_LIMIT = _advice(
    "This number sent too many messages too quickly.",
    "Wait a minute and send it again.")

PAIR_RATE_LIMIT = _advice(
    "Too many messages went to this customer in a short time.",
    "Wait a few minutes before messaging this customer again.")

OWN_NUMBER = _advice(
    "The customer's number is this business's own WhatsApp number.",
    "A number can't message itself. Use a different phone to test.")

TEMPLATE_PROBLEM = _advice(
    "Meta rejected the template.",
    "Check in WhatsApp Manager that the template is approved in this language and that every variable is filled.",
    action_label="Open message templates", action_url=TEMPLATES_URL)

TEMPLATE_MISSING = _advice(
    "Meta can't find this template in this language.",
    "Check the template's name and language in WhatsApp Manager, or pick another one.",
    action_label="Open message templates", action_url=TEMPLATES_URL)

TEMPLATE_PARAMETERS = _advice(
    "The template's variables don't match what Meta expects.",
    "Fill in every variable the template has, in the right format.")

TEMPLATE_PAUSED = _advice(
    "Meta paused or disabled this template because of its quality.",
    "Edit the template or pick another one in WhatsApp Manager.",
    action_label="Open message templates", action_url=TEMPLATES_URL)

MEDIA_PROBLEM = _advice(
    "Meta couldn't send the attached file.",
    "Check the file type and size are allowed on WhatsApp, then send it again.")

OTHER_APP_HAS_CHAT = _advice(
    "Another app connected to your Page or Instagram account is handling this chat, so Meta refused the reply.",
    "Reply from that app, or make ChatterMate the default app under Conversation routing in your Page's settings.",
    action_label="Open Page settings", action_url=CONVERSATION_ROUTING_URL, help_url="")

MESSENGER_UNAVAILABLE = _advice(
    "This person isn't available on Messenger right now.",
    "They may have blocked the Page or deleted their account. Reach them another way.")

ACCOUNT_OFF = _advice(
    "This channel account is turned off in ChatterMate.",
    "Turn it back on in Settings, Integrations.", NUMBER)

# Platform code -> advice, for codes that aren't the number's own problem
# (those come from whatsapp_send_problems.ADVICE, below)
CODE_ADVICE: Dict[str, FailureAdvice] = {
    TEST_NUMBER_RECIPIENT: TEST_NUMBER,
    "131047": WINDOW_CLOSED_TEMPLATE,
    "190": TOKEN_EXPIRED,
    "102": TOKEN_EXPIRED,
    "10": NO_PERMISSION,
    "200": NO_PERMISSION,
    "131005": NO_PERMISSION,
    "368": POLICY_BLOCKED,
    "131048": SPAM_LIMITED,
    "131026": UNDELIVERABLE,
    "131049": ECOSYSTEM_LIMIT,
    "130429": THROUGHPUT_LIMIT,
    "80007": THROUGHPUT_LIMIT,
    "4": THROUGHPUT_LIMIT,
    "613": THROUGHPUT_LIMIT,
    "131056": PAIR_RATE_LIMIT,
    "131021": OWN_NUMBER,
    "132001": TEMPLATE_MISSING,
    "132000": TEMPLATE_PARAMETERS,
    "132012": TEMPLATE_PARAMETERS,
    "132015": TEMPLATE_PAUSED,
    "132016": TEMPLATE_PAUSED,
    "131052": MEDIA_PROBLEM,
    "131053": MEDIA_PROBLEM,
    "551": MESSENGER_UNAVAILABLE,
}

# Messenger/Instagram answer several different problems with the same code (10,
# "permission") and tell them apart by error_subcode. The text comes in the
# Page's own language, so it can't be matched.
# https://developers.facebook.com/docs/messenger-platform/error-codes
SUBCODE_ADVICE: Dict[str, FailureAdvice] = {
    "2018278": WINDOW_CLOSED,
    "2018065": WINDOW_CLOSED,
    "2534022": WINDOW_CLOSED,
    "2018108": MESSENGER_UNAVAILABLE,
    "2018300": OTHER_APP_HAS_CHAT,
    "2534037": OTHER_APP_HAS_CHAT,
}


def most_specific_code(code: Optional[int], subcode: Optional[int]) -> Optional[str]:
    """The platform's code to keep for a refused send: its subcode when that is
    the one that says what went wrong, else the code."""
    if subcode is not None and str(subcode) in SUBCODE_ADVICE:
        return str(subcode)
    return str(code) if code is not None else None


def code_from(reason: Optional[str], code: Union[str, int, None] = None) -> Optional[str]:
    """The platform code: the one given, else the one in Meta's text."""
    if code is not None and str(code).strip():
        return str(code).strip()
    match = _CODE_IN_TEXT.match(reason or "")
    return match.group(1) if match else None


def is_page_role_lost(reason: Optional[str]) -> bool:
    """Whether Meta refused because whoever connected the Page can't manage it anymore."""
    return _PAGE_ROLE_LOST in (reason or "").lower()


def meta_text(reason: Optional[str]) -> Optional[str]:
    """Meta's own words without the "(#123)" prefix; None for our generic words."""
    if not reason or reason in _NO_TEXT or reason in (WINDOW_EXPIRED, ACCOUNT_INACTIVE):
        return None
    return _CODE_IN_TEXT.sub("", reason).strip() or None


def _advice_for_code(code: Optional[str]) -> Optional[FailureAdvice]:
    return SUBCODE_ADVICE.get(code or "") or CODE_ADVICE.get(code or "")


def advice_for_failure(reason: Optional[str], code: Union[str, int, None] = None,
                       *, can_template: bool = False, auth_failed: bool = False) -> FailureAdvice:
    """Plain advice for why a message didn't arrive.

    `reason` is what was stored: Meta's text or one of our own words.
    `can_template`: a closed window a WhatsApp template could reopen.
    `auth_failed`: the platform refused the account's credentials."""
    code = code_from(reason, code)
    if reason == WINDOW_EXPIRED:
        return WINDOW_CLOSED_TEMPLATE if can_template else WINDOW_CLOSED
    if reason == ACCOUNT_INACTIVE:
        return ACCOUNT_OFF
    if code == "10" and _OUTSIDE_WINDOW in (reason or "").lower():
        # Messenger/Instagram send a closed window as a permission error
        return FailureAdvice(**{**asdict(WINDOW_CLOSED), "code": code})
    advice = PAGE_ROLE_LOST if is_page_role_lost(reason) else _advice_for_code(code)
    if advice is None and auth_failed:
        advice = ACCESS_LOST
    if advice is None and code in NUMBER_ADVICE:
        # The account card has the full steps for these
        number = NUMBER_ADVICE[code]
        advice = _advice(f"{number.title}.",
                         "Open the WhatsApp card in Settings, Integrations for the steps.",
                         NUMBER, action_label=number.action_label, action_url=number.action_url)
    if advice is None and code and code.startswith("132"):
        advice = TEMPLATE_PROBLEM
    if advice is None:
        text = meta_text(reason)
        # The platform's own words: better than a guess of ours
        advice = _advice(
            text or "The message couldn't be delivered.",
            "Try sending it again. If it keeps failing, check this account's alerts on the platform "
            "(for WhatsApp: WhatsApp Manager)." if text else "Try sending it again.")
    return FailureAdvice(**{**asdict(advice), "code": code})


def plain_failure(reason: Optional[str], code: Union[str, int, None] = None) -> str:
    """One sentence pair for an error shown in place (a refused template send)."""
    advice = advice_for_failure(reason, code)
    return f"{advice.reason} {advice.fix}"
