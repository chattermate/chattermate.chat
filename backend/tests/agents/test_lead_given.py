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
"""

import pytest

from app.agents.lead_given import given_number_note, has_phone_like_number


class TestHasPhoneLikeNumber:
    @pytest.mark.parametrize("message", [
        "2 pm mana luis 99990123",
        "99990123 ana 2 pm",
        "sabado 3 9999 0123 ana",
        "it's +1 (555) 010-7788, thanks",
        "sam 9999-0123.",
        "whatsapp:99990123",
        "luis,99990123",
        "99 99 0123 ana",
        "25-12-2026 99990123",
        "2026-12-26 99990123 sam",
        "رقمي ٠١٢٣٤٥٦٧٨٩",
    ])
    def test_a_phone_number_counts(self, message):
        assert has_phone_like_number(message)

    @pytest.mark.parametrize("message", [
        "", None, "tomorrow at 2 pm", "do you have 1500 or 2000?", "the 25-12-2026 please", "2026-12-26",
        "open 2024-2025?", "from 25.12.2026 to 28.12.2026.", "order #12345678", "https://shop.example/p/12345678", "$12345678", "1,234,567.50",
        "card 4111 1111 1111 1111",
    ])
    def test_other_numbers_do_not(self, message):
        assert not has_phone_like_number(message)

    def test_pasted_text_is_skipped(self):
        """A business pasted its handbook, support line included, into every message."""
        assert not has_phone_like_number("Handbook. Support phone: 99990123. " + "word " * 80)


class TestGivenNumberNote:
    def test_no_number_no_note(self):
        assert given_number_note(["hello", "friday 3 pm"]) == ""
        assert given_number_note([]) == ""

    def test_a_number_in_any_message_counts(self):
        note = given_number_note(["sam 99990123", "friday 3 pm"])

        assert "do NOT ask for a phone or WhatsApp number" in note

    def test_an_order_number_is_not_a_phone_number(self):
        """The number is never quoted: quoted, a voucher code was saved as the phone."""
        note = given_number_note(["my voucher is 20481234"])

        assert "Leave lead_phone empty" in note
        assert "20481234" not in note
