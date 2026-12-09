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

from app.agents.chat_agent import _GROQ_JSON_TOOL_SCHEMA, _build_chat_response_from_capture
from app.agents.lead_fields import (
    LEAD_EXTRA_INSTRUCTION, STANDARD_LEAD_SLOTS, describe_lead_field, fit_to_options, has_custom_fields,
    lead_extra_values,
)
from app.models.schemas.chat import ChatResponse

DEMO_TIME = {"key": "preferred_demo_time", "label": "Preferred demo time", "enabled": True}
SPORT = {"key": "sport", "label": "Sport", "enabled": True, "options": ["Tennis", "Golf"]}


class TestEveryFieldHasAPlaceInTheReply:
    """Groq rejects a json-tool call that carries a field its schema doesn't
    have (prod 2026-12-08: lead_preferred_demo_time), so every field the
    lead-capture prompt names must exist in the schema."""

    @pytest.mark.parametrize("slot", [*STANDARD_LEAD_SLOTS.values(), "lead_extra"])
    def test_the_groq_json_tool_has_the_slot(self, slot):
        assert slot in _GROQ_JSON_TOOL_SCHEMA["properties"]

    @pytest.mark.parametrize("slot", [*STANDARD_LEAD_SLOTS.values(), "lead_extra"])
    def test_the_response_model_has_the_slot(self, slot):
        assert slot in ChatResponse.model_fields

    def test_every_groq_field_is_a_response_field(self):
        assert set(_GROQ_JSON_TOOL_SCHEMA["properties"]) <= set(ChatResponse.model_fields)

    def test_a_lead_extra_item_is_only_key_and_value(self):
        items = _GROQ_JSON_TOOL_SCHEMA["properties"]["lead_extra"]["items"]
        assert sorted(items["required"]) == ["key", "value"]
        assert set(items["properties"]) == {"key", "value"}
        assert items["additionalProperties"] is False

    def test_the_instruction_names_the_slot(self):
        assert "lead_extra" in LEAD_EXTRA_INSTRUCTION


class TestDescribeLeadField:
    def test_a_custom_field_shows_its_key(self):
        assert describe_lead_field(DEMO_TIME) == "Preferred demo time [key: preferred_demo_time]"

    def test_a_standard_field_has_no_key(self):
        assert describe_lead_field({"key": "email", "standard": True, "enabled": True}) == "email"

    def test_options_come_before_the_key(self):
        assert describe_lead_field(SPORT) == "Sport (exactly one of: Tennis | Golf) [key: sport]"

    def test_a_disabled_field_is_left_out(self):
        assert describe_lead_field({**DEMO_TIME, "enabled": False}) is None

    def test_only_enabled_custom_fields_count(self):
        assert has_custom_fields([{"key": "email", "enabled": True}, DEMO_TIME])
        assert not has_custom_fields([{"key": "email", "enabled": True}, {**DEMO_TIME, "enabled": False}])


    def test_the_instruction_says_to_pick_an_option(self):
        assert "must be one of them, copied exactly" in LEAD_EXTRA_INSTRUCTION


class TestFitToOptions:
    """Fields with options feed CRM picklists, so only a listed option is kept."""

    FIELDS = [SPORT, DEMO_TIME]

    def test_an_option_is_kept_as_configured(self):
        assert fit_to_options(self.FIELDS, {"sport": " golf "}) == {"sport": "Golf"}

    def test_an_answer_that_is_no_option_is_dropped(self):
        assert fit_to_options(self.FIELDS, {"sport": "about 30 people", "email": "a@b.co"}) == {"email": "a@b.co"}

    def test_free_text_fields_are_untouched(self):
        assert fit_to_options(self.FIELDS, {"preferred_demo_time": "Monday 11am"}) == {"preferred_demo_time": "Monday 11am"}

    def test_blank_options_mean_free_text(self):
        assert fit_to_options([{"key": "sport", "options": ["", " "]}], {"sport": "Chess"}) == {"sport": "Chess"}


def reply(**fields) -> ChatResponse:
    return ChatResponse(message="Thanks!", transfer_to_human=False, end_chat=False,
                        request_rating=False, create_ticket=False, **fields)


class TestLeadExtra:
    def test_values_are_read_by_key(self):
        response = reply(lead_extra=[{"key": "preferred_demo_time", "value": "Tuesday 3pm"}])
        assert lead_extra_values(response) == {"preferred_demo_time": "Tuesday 3pm"}

    def test_a_dict_is_taken_as_items(self):
        assert lead_extra_values(reply(lead_extra={"sport": "Golf"})) == {"sport": "Golf"}

    def test_a_number_is_kept_as_text(self):
        assert lead_extra_values(reply(lead_extra=[{"key": "team_size", "value": 40}])) == {"team_size": "40"}

    @pytest.mark.parametrize("bad", ["Golf", [{"key": "", "value": "x"}], [{"key": "sport"}], ["junk", 3],
                                     [{"key": "sport", "value": ["Golf"]}], [{"key": "sport", "value": True}]])
    def test_unusable_items_are_dropped_not_raised(self, bad):
        assert lead_extra_values(reply(lead_extra=bad)) == {}

    def test_the_groq_tool_arguments_carry_it(self):
        response = _build_chat_response_from_capture({
            "message": "Booked!", "request_lead_capture": True, "lead_email": "jane@acme.com",
            "lead_extra": [{"key": "sport", "value": "Tennis"}],
        })
        assert response.message == "Booked!"
        assert lead_extra_values(response) == {"sport": "Tennis"}
