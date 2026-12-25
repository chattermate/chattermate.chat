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

An agent only offers a person it can really reach. Every agent used to be told to
"offer to connect the visitor with the team", even with handover off, so visitors
were promised someone who never came.
"""

from unittest.mock import Mock

import pytest

from app.agents.reach_the_team import OFFER_THE_TEAM, handover_off_rule, no_false_promises, offer_without_an_answer
from app.core.config import settings
from tests.agents.prompt_matrix import CASES, build_agent, flat_prompt, golden_path, raw_prompt, switch_off_all

ABILITY = "ability to transfer this conversation to a human agent"
NO_PROMISES = "NEVER say or imply that you will transfer"
# These can hand over, or are a workflow step whose workflow does
UNCHANGED = [name for name, case in CASES.items() if case.get("groups") or case.get("workflow")]


@pytest.fixture(autouse=True)
def only_this_switch(monkeypatch):
    switch_off_all(monkeypatch)
    monkeypatch.setattr(settings, "AGENT_OFFER_TEAM_ONLY_IF_REACHABLE", True)


@pytest.mark.parametrize("case", sorted(UNCHANGED))
def test_an_agent_that_can_hand_over_keeps_its_prompt(case):
    assert raw_prompt(build_agent(**CASES[case])) == golden_path(case).read_text(encoding="utf-8")


def test_a_workflow_step_without_handover_keeps_its_prompt(monkeypatch):
    prompt = raw_prompt(build_agent(transfer=False, workflow=True))
    monkeypatch.setattr(settings, "AGENT_OFFER_TEAM_ONLY_IF_REACHABLE", False)

    assert prompt == raw_prompt(build_agent(transfer=False, workflow=True))


@pytest.mark.parametrize("setup", [dict(transfer=False), dict(transfer=True, groups=[])],
                         ids=["handover off", "handover on with no team"])
def test_an_agent_that_cannot_hand_over_never_offers_the_team(setup):
    prompt = flat_prompt(build_agent(**setup))

    assert OFFER_THE_TEAM not in prompt
    assert ABILITY not in prompt
    assert NO_PROMISES in prompt
    # A setting on this agent, not a claim about what the business can do
    assert "not a fact about the business or its product" in prompt


def test_a_ticket_is_offered_only_by_an_agent_that_can_open_one():
    assert "offer to open a ticket" in flat_prompt(build_agent(transfer=False, ticketing=True))
    assert "ticket" not in flat_prompt(build_agent(transfer=False))


def test_a_lead_agent_takes_details_for_a_follow_up():
    prompt = flat_prompt(build_agent(transfer=False, lead=True))

    assert "then help them yourself or ask for their contact details (LEAD CAPTURE)" in prompt
    assert "or have someone contact them, until you have recorded their contact details in this chat." in prompt
    assert "opened a ticket" not in prompt


def test_an_agent_with_tools_may_confirm_what_a_tool_arranged():
    arranged = "until a tool you used in this chat has really arranged it"

    assert arranged in flat_prompt(build_agent(transfer=False, mcp_tools=[Mock()]))
    assert arranged not in flat_prompt(build_agent(transfer=False))


def test_the_rules_name_only_what_the_agent_can_do():
    assert "nothing would happen" in no_false_promises(can_open_ticket=False, takes_contact_details=False)
    both = no_false_promises(can_open_ticket=True, takes_contact_details=True)
    assert "until you have opened a ticket in this chat or you have recorded their contact details" in both
    assert "ticket" not in offer_without_an_answer(can_open_ticket=False)
    neither = handover_off_rule(can_open_ticket=False, takes_contact_details=False)
    assert "ticket" not in neither and "contact details" not in neither
