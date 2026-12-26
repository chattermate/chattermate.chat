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

Reminds a lead-capture agent that the visitor already typed a phone number.

A visitor who wrote "2 pm tomorrow sam 99990123" was asked for a WhatsApp number
in the next reply: with no label on it, models doubt what the number is. A
general rule in the prompt barely helped; a reminder on the turns it applies to did.
"""

import re
from typing import Iterable

# How many of the visitor's latest messages are read
GIVEN_MESSAGES_READ = 20
# Longer messages are pasted text, whose numbers aren't the visitor's own
_MAX_MESSAGE_CHARS = 300
_MIN_DIGITS, _MAX_DIGITS = 7, 15

# Not part of a word, link, order reference ("#1234567") or price
_NUMBER = re.compile(r"(?<![\w/#.=@$€£-])\+?\(?\d[\d ().-]{5,20}\d(?![\w/@]|[.,]\d)")
# Dates and year ranges, taken out first: "25-12-2026 99990123" is a date and a number
_YEAR = r"(?:19|20)\d{2}"
_DATE = re.compile(
    rf"(?<![\d.-])(?:{_YEAR}[-.]\d{{1,2}}[-.]\d{{1,2}}|\d{{1,2}}[-.]\d{{1,2}}[-.]{_YEAR}|{_YEAR} ?- ?{_YEAR})(?![\d-])"
)


def has_phone_like_number(message: str) -> bool:
    """Whether a message the visitor typed holds a number as long as a phone's."""
    if not message or len(message) > _MAX_MESSAGE_CHARS:
        return False
    return any(
        _MIN_DIGITS <= sum(character.isdigit() for character in candidate) <= _MAX_DIGITS
        for candidate in _NUMBER.findall(_DATE.sub("|", message))
    )


_NOTE = (
    "\n\nTHE VISITOR HAS TYPED A LONG NUMBER in this conversation. Before you ask for a phone or WhatsApp number, "
    "find it and read what they said it is."
    " (a) They called it something else, such as an order, voucher, booking or account number, a code or a price: "
    "it is not a phone number. Leave lead_phone empty and ask for their number as usual."
    " (b) They sent it on its own, beside their name or a day and time, or after you asked for contact details: it "
    "is their phone number and their WhatsApp number, complete as typed. You have it: do NOT ask for a phone or "
    "WhatsApp number or a confirmation, nor for a country code unless your instructions want one."
)


def given_number_note(messages: Iterable[str]) -> str:
    """The prompt's line for a visitor who typed what may be a phone number, or "".

    It doesn't quote the number: quoted, a voucher code went into lead_phone too.
    """
    return _NOTE if any(has_phone_like_number(message) for message in messages) else ""
