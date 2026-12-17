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

from app.channels.whatsapp_number_status import (
    BLOCKED, LIMITED, PENDING, READY, TEST, is_test_number, kept_fields, number_status,
)


def test_meta_test_number_is_named_as_such():
    # The number Marcos Antequera connected on 9 Dec 2026
    status = number_status({"display_phone_number": "+1 555-179-0204", "quality_rating": "UNKNOWN"})
    assert status.state == TEST
    assert status.headline == "Test number: can only message up to 5 numbers you add in Meta"
    assert any("API Setup" in d for d in status.details)
    assert is_test_number({"account_mode": "SANDBOX", "display_phone_number": "+44 20 7946 0000"})
    assert not is_test_number({"display_phone_number": "+1 415 555 0100", "account_mode": "LIVE"})


@pytest.mark.parametrize("fields, state, words", [
    ({"display_phone_number": "+27 76 000 0000", "account_mode": "LIVE", "name_status": "APPROVED",
      "quality_rating": "GREEN", "messaging_limit_tier": "TIER_250"}, READY, "Ready"),
    ({"display_phone_number": "+27 76 000 0000", "name_status": "PENDING_REVIEW"}, PENDING, "pending review"),
    ({"display_phone_number": "+27 76 000 0000", "name_status": "DECLINED"}, LIMITED, "rejected"),
    ({"display_phone_number": "+27 76 000 0000", "quality_rating": "RED"}, LIMITED, "Low quality"),
    ({"display_phone_number": "+27 76 000 0000", "code_verification_status": "EXPIRED"}, PENDING, "verification expired"),
    ({"display_phone_number": "+27 76 000 0000", "code_verification_status": "EXPIRED",
      "health_status": {"can_send_message": "LIMITED"}}, PENDING, "verification expired"),
    # Expired long ago, and Meta says it sends: nothing to fix
    ({"display_phone_number": "+91 74830 91307", "account_mode": "LIVE", "name_status": "APPROVED",
      "quality_rating": "GREEN", "code_verification_status": "EXPIRED",
      "health_status": {"can_send_message": "AVAILABLE"}}, READY, "Ready"),
    ({"display_phone_number": "+1 555 000 0000", "health_status": {"can_send_message": "BLOCKED"}}, BLOCKED, "Blocked"),
])
def test_status_line(fields, state, words):
    status = number_status(fields)
    assert status.state == state and words in status.headline


def test_details_say_the_daily_limit_quality_and_limits():
    status = number_status({
        "display_phone_number": "+27 76", "messaging_limit_tier": "TIER_1K", "quality_rating": "YELLOW",
        "health_status": {"can_send_message": "LIMITED", "entities": [
            {"entity_type": "BUSINESS", "can_send_message": "LIMITED", "errors": [{"error_code": 141010}]}]},
    })
    assert status.state == READY
    assert status.details[0] == "Can start chats with up to 1,000 customers a day."
    assert any("medium" in d for d in status.details)
    assert any("isn't verified" in d for d in status.details)


def test_nothing_read_yet():
    assert number_status(None) is None and number_status({}) is None


def test_only_status_fields_are_kept():
    assert kept_fields({"id": "1", "display_phone_number": "+1", "quality_rating": None,
                        "name_status": "APPROVED"}) == {"display_phone_number": "+1", "name_status": "APPROVED"}
