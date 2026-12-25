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

"You are unable to answer" as a reason to hand over sent customers asking about a
product to a team that was away, over one missing detail. What the model does with
the new rule is checked in tests_live/test_tools_and_handover_live.py.
"""

import pytest

from app.agents.handover_prompt import tools_or_person_rules
from app.core.config import settings
from tests.agents.prompt_matrix import CASES, build_agent, flat_prompt, golden_path, raw_prompt, switch_off_all

UNABLE_TO_ANSWER = "You are unable to answer the customer's question"
NOT_A_REASON = "it is not a reason to transfer"
OWN_RULE = "If the business's own instructions say to transfer when you don't know, transfer in this reply."
ACCEPTS_THE_OFFER = "did you offer the team in your last message and they accept"
CAN_HAND_OVER = [name for name, case in CASES.items() if case["transfer"] and case.get("groups") and not case.get("workflow")]


@pytest.fixture(autouse=True)
def only_these_switches(monkeypatch):
    switch_off_all(monkeypatch)
    # With this one an agent with no team counts as unable to hand over
    monkeypatch.setattr(settings, "AGENT_OFFER_TEAM_ONLY_IF_REACHABLE", True)
    monkeypatch.setattr(settings, "AGENT_ANSWER_BEFORE_HANDOVER", True)


@pytest.mark.parametrize("case", sorted(CAN_HAND_OVER))
def test_a_question_it_cannot_fully_answer_is_not_handed_over(case):
    prompt = flat_prompt(build_agent(**CASES[case]))

    assert UNABLE_TO_ANSWER not in prompt
    assert NOT_A_REASON in prompt
    assert "say plainly what you do not, and offer to connect them with the team" in prompt


@pytest.mark.parametrize("case", sorted(CAN_HAND_OVER))
def test_what_only_a_person_can_do_is_still_handed_over_at_once(case):
    prompt = flat_prompt(build_agent(**CASES[case]))

    assert "Transfer in this reply, without asking first" in prompt
    assert "a refund, a damaged or wrong order, a cancellation, a change or a booking" in prompt
    assert "The customer asks for a person, or says yes to your offer of one" in prompt


def test_the_owners_own_rule_comes_before_the_exception():
    prompt = flat_prompt(build_agent(transfer=True, groups=["support"]))

    assert prompt.index(OWN_RULE) < prompt.index(NOT_A_REASON)


@pytest.mark.parametrize("changes_orders", [False, True])
def test_yes_to_the_offer_counts_as_asking_for_a_person(changes_orders):
    assert ACCEPTS_THE_OFFER in tools_or_person_rules(changes_orders, answer_first=True)
    assert ACCEPTS_THE_OFFER not in tools_or_person_rules(changes_orders)


def test_an_agent_with_tools_gets_that_check():
    assert ACCEPTS_THE_OFFER in flat_prompt(build_agent(transfer=True, groups=["support"], ticketing=True))


@pytest.mark.parametrize("setup", [dict(transfer=False), dict(transfer=True, groups=[])],
                         ids=["handover off", "handover on with no team"])
def test_an_agent_that_cannot_hand_over_is_untouched(setup, monkeypatch):
    prompt = raw_prompt(build_agent(**setup))
    monkeypatch.setattr(settings, "AGENT_ANSWER_BEFORE_HANDOVER", False)

    assert prompt == raw_prompt(build_agent(**setup))


def test_a_workflow_step_keeps_its_prompt():
    assert raw_prompt(build_agent(**CASES["workflow"])) == golden_path("workflow").read_text(encoding="utf-8")
