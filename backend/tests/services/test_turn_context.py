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

import asyncio
from unittest.mock import patch

import pytest

from app.services import turn_context
from app.services.turn_context import TurnInput, collect, with_turn_context

TURN = TurnInput(session_id="s-1", org_id="o-1", agent_id="a-1", customer_id="c-1", message="It says error 42")


@pytest.fixture(autouse=True)
def no_providers():
    turn_context.reset()
    with patch.object(turn_context, "load_extensions"):
        yield
    turn_context.reset()


@pytest.mark.asyncio
async def test_nothing_extra_without_a_provider():
    assert await collect(TURN) is None


@pytest.mark.asyncio
async def test_joins_what_the_providers_add_and_skips_empty_ones():
    async def screen(turn):
        return f"Screen for: {turn.message}"

    async def nothing(_):
        return "  "

    turn_context.register(screen)
    turn_context.register(screen)  # once only
    turn_context.register(nothing)
    assert await collect(TURN) == "Screen for: It says error 42"


@pytest.mark.asyncio
async def test_a_failing_provider_never_breaks_the_reply():
    async def broken(_):
        raise RuntimeError("model down")

    async def fine(_):
        return "fine"

    turn_context.register(broken)
    turn_context.register(fine)
    assert await collect(TURN) == "fine"


@pytest.mark.asyncio
async def test_a_hanging_provider_is_dropped_at_its_time():
    async def hangs(_):
        await asyncio.sleep(10)
        return "late"

    turn_context.register(hangs)
    with patch.object(turn_context, "PROVIDER_TIMEOUT_SECONDS", 0.01):
        assert await collect(TURN) is None


def test_adds_the_text_last_to_the_agent_context():
    kwargs = {"model_name": "m", "extra_context": "Page: /settings"}
    assert with_turn_context(kwargs, "Screen: Save is greyed out")["extra_context"] == \
        "Page: /settings\n\nScreen: Save is greyed out"
    assert with_turn_context({"extra_context": None}, "Screen")["extra_context"] == "Screen"
    assert with_turn_context(kwargs, None) is kwargs
    # The caller's arguments are not changed
    assert kwargs["extra_context"] == "Page: /settings"
