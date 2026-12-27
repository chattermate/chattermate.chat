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

The business's own instructions on asking for contact details win over lead
capture. An agent told "only ask for an email once they want a demo" asked
everyone, because the lead rules sit after its instructions.
"""

import pytest

from app.agents.lead_ask import LEAD_END_CHAT, LEAD_END_CHAT_BY_INSTRUCTIONS
from app.core.config import settings
from tests.agents.prompt_matrix import CASES, build_agent, golden_path, raw_prompt, switch_off_all


@pytest.fixture(autouse=True)
def only_this_switch(monkeypatch):
    switch_off_all(monkeypatch)
    monkeypatch.setattr(settings, "AGENT_LEAD_DEFERS_TO_INSTRUCTIONS", True)


@pytest.mark.parametrize("case", sorted(CASES))
def test_it_changes_only_the_end_chat_rule_of_a_pending_lead(case):
    golden = golden_path(case).read_text(encoding="utf-8")
    assert (LEAD_END_CHAT in golden) == bool(CASES[case].get("lead"))

    assert raw_prompt(build_agent(**CASES[case])) == golden.replace(LEAD_END_CHAT, LEAD_END_CHAT_BY_INSTRUCTIONS)


def test_the_rule_comes_after_the_instructions_and_the_lead_rules():
    prompt = raw_prompt(build_agent(lead=True, instructions=["Only ask for an email once they want a demo."]))

    rule = prompt.index(LEAD_END_CHAT_BY_INSTRUCTIONS)
    assert prompt.index("Only ask for an email") < prompt.index("LEAD CAPTURE") < rule
