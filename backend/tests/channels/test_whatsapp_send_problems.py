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

from app.channels.whatsapp_send_problems import (
    ADVICE,
    GENERIC,
    LIMIT_NOTES,
    META_SIDE,
    SendProblem,
    advice_for,
    graph_error_code,
    health_limits,
    health_says_available,
    problem_from_health,
)


def _entity(kind, state, *errors):
    return {"entity_type": kind, "can_send_message": state,
            "errors": [{"error_code": code, "error_description": text} for code, text in errors]}


# DustAndFry and Deal By Deal on 2 Dec 2026: new embedded-signup numbers whose
# WhatsApp Business account has no card, in an unverified business
NO_CARD_UNVERIFIED = {"can_send_message": "BLOCKED", "entities": [
    _entity("PHONE_NUMBER", "LIMITED", (138024, "Calling cannot use SIP")),
    _entity("WABA", "BLOCKED", (141006, "There is an error with the payment method.")),
    _entity("BUSINESS", "LIMITED", (141010, "Not verified.")),
]}

# Legends and Legacies on 30 Nov 2026: every reply failed as "locked" while
# Meta's health check showed nothing blocking
ALL_AVAILABLE = {"can_send_message": "LIMITED", "entities": [
    _entity("PHONE_NUMBER", "LIMITED", (141011, "Display name not approved.")),
    _entity("WABA", "AVAILABLE"),
    _entity("BUSINESS", "AVAILABLE"),
]}


class TestHealth:
    def test_a_missing_card_is_the_cause_and_unverified_is_a_note(self):
        problem = problem_from_health(NO_CARD_UNVERIFIED)

        assert problem == SendProblem(error="There is an error with the payment method.",
                                      code="141006", limits=("141010",))

    def test_a_number_that_can_send_has_no_problem(self):
        assert problem_from_health(ALL_AVAILABLE) is None
        assert health_says_available(ALL_AVAILABLE) is True

    def test_unreadable_health_is_neither_blocked_nor_available(self):
        assert problem_from_health(None) is None
        assert health_says_available(None) is False

    def test_blocked_with_no_errors_listed_still_says_so(self):
        problem = problem_from_health({"can_send_message": "BLOCKED"})
        assert problem.code is None and problem.error

    def test_a_known_code_wins_over_an_unknown_one(self):
        health = {"can_send_message": "BLOCKED", "entities": [
            _entity("PHONE_NUMBER", "BLOCKED", (999999, "Something new")),
            _entity("WABA", "BLOCKED", (141006, "Payment")),
        ]}
        assert problem_from_health(health).code == "141006"

    def test_an_unknown_blocking_code_is_kept(self):
        health = {"can_send_message": "BLOCKED", "entities": [
            _entity("WABA", "BLOCKED", (999999, "Something new"))]}
        assert problem_from_health(health) == SendProblem(error="Something new", code="999999")

    def test_limits_ignore_calling_and_repeats(self):
        health = {"entities": [
            _entity("PHONE_NUMBER", "LIMITED", (138024, "SIP")),
            _entity("BUSINESS", "LIMITED", (141010, "Not verified."), (141010, "Again")),
        ]}
        assert health_limits(health) == ("141010",)


class TestAdvice:
    @pytest.mark.parametrize("code", ["141006", "131042"])
    def test_a_payment_problem_says_where_to_add_a_card(self, code):
        advice = advice_for(SendProblem(error="x", code=code))

        assert "payment method" in advice.title
        assert advice.steps[0].startswith("Open business.facebook.com")
        assert "Billing and payments" in advice.steps[1]
        assert "Payment methods" in advice.steps[-1]
        assert any("free" in note and "card" in note for note in advice.notes)
        assert any("up to about a day" in note for note in advice.notes)
        assert advice.reconnect is False

    def test_unverified_business_only_limits_new_chats(self):
        advice = advice_for(problem_from_health(NO_CARD_UNVERIFIED))
        assert advice.notes[-1] == LIMIT_NOTES["141010"]
        assert "not replies" in advice.notes[-1]

    def test_a_lock_meta_cannot_explain_needs_a_review(self):
        advice = advice_for(SendProblem(error="Business account has been locked.",
                                        code="131031", health_ok=True))

        assert "Account quality" in " ".join(advice.steps)
        assert "Request review" in advice.steps[-1]
        assert "Billing" not in " ".join(advice.steps)

    def test_a_lock_with_unknown_health_checks_the_card_first(self):
        advice = advice_for(SendProblem(error="Business account has been locked.", code="131031"))

        assert "Payment methods" in advice.steps[1]
        assert "Request review" in advice.steps[-1]

    @pytest.mark.parametrize("code", ["133010", "133005"])
    def test_registration_problems_end_with_a_reconnect(self, code):
        assert advice_for(SendProblem(error="x", code=code)).reconnect is True

    @pytest.mark.parametrize("code", [None, "999999"])
    def test_unknown_codes_get_the_generic_advice(self, code):
        advice = advice_for(SendProblem(error="x", code=code))
        assert advice == GENERIC
        assert "WhatsApp Manager" in advice.steps[0]

    def test_every_piece_of_advice_is_complete(self):
        for advice in [*ADVICE.values(), GENERIC]:
            assert advice.title and advice.steps and advice.action_url.startswith("https://")
        assert "not a ChatterMate issue" in META_SIDE


class TestStoredShape:
    def test_round_trips_through_settings(self):
        problem = SendProblem(error="x", code="131031", limits=("141010",), health_ok=True)
        assert SendProblem.from_setting(problem.to_setting()) == problem

    @pytest.mark.parametrize("value", [None, "text", {}, {"error": ""}])
    def test_anything_else_is_no_problem(self, value):
        assert SendProblem.from_setting(value) is None


@pytest.mark.parametrize("body,code", [
    ({"error": {"code": 133005, "message": "PIN"}}, "133005"),
    ({"error": {"message": "no code"}}, None),
    ({"error": "text"}, None),
    (None, None),
])
def test_graph_error_code(body, code):
    assert graph_error_code(body) == code
