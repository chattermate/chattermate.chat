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

"""What the AI is told about who it is opening a ticket for."""
from types import SimpleNamespace

import pytest

from tests.agents.prompt_matrix import build_agent, flat_prompt, switch_off_all

ASKS_WHO_THEY_ARE = "collect the customer's identity"


@pytest.fixture(autouse=True)
def only_this_switch(monkeypatch):
    switch_off_all(monkeypatch)


def _prompt(**customer):
    known = SimpleNamespace(**{"email": "a1b2@noemail.com", "full_name": None, "external_id": None, **customer})
    return flat_prompt(build_agent(ticketing=True, customer=known))


def test_someone_known_by_their_id_is_not_asked_for_an_email():
    prompt = _prompt(external_id="emp-0042")

    assert 'account ID "emp-0042"' in prompt
    assert ASKS_WHO_THEY_ARE not in prompt
    assert "noemail.com" not in prompt


def test_an_anonymous_visitor_still_is():
    assert ASKS_WHO_THEY_ARE in _prompt()


def test_someone_known_by_their_id_is_not_asked_for_lead_details():
    def asks(**customer):
        known = SimpleNamespace(**{"email": "a1b2@noemail.com", "full_name": None, "external_id": None, **customer})
        return "lead_email" in flat_prompt(build_agent(lead=True, customer=known))

    assert asks()
    assert not asks(external_id="emp-0042")
