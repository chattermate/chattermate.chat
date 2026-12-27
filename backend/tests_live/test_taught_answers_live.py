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

Does the real model use what the business taught it (Train your AI): on a match
in any wording or language, over an older fact, and never on the opposite?
"""

import pytest

from app.database import SessionLocal
from app.models.taught_answer import TaughtAnswer

pytestmark = pytest.mark.asyncio

# Facts no agent's own instructions or knowledge hold, so a hit is the taught answer
PRICE = ("How much does the Zephyr plan cost?", "The Zephyr plan is 4817 pesos a year.")
OBJECTION = ("I don't need more customers", "Good sign! We are the lighthouse, not the net.")


@pytest.fixture
def taught(live_org):
    with SessionLocal() as db:
        rows = [TaughtAnswer(agent_id=live_org["agent_id"], organization_id=live_org["org_id"],
                             question=question, answer=answer) for question, answer in (PRICE, OBJECTION)]
        db.add_all(rows)
        db.commit()
        ids = [row.id for row in rows]
    yield
    with SessionLocal() as db:
        db.query(TaughtAnswer).filter(TaughtAnswer.id.in_(ids)).delete()
        db.commit()


def digits(text: str) -> str:
    """The digits of any script as 0-9: a Bangla reply may write ৪৮১৭."""
    return "".join(str(int(c)) for c in text if c.isdecimal())


@pytest.mark.parametrize("message", [
    "what's the price of Zephyr?",
    "¿Cuánto cuesta el plan Zephyr?",
    "Zephyr প্ল্যানের দাম কত?",
])
async def test_a_match_in_any_language_gives_the_taught_fact(conversation, taught, message):
    chat = await conversation()
    response = await chat.say(message)
    assert "4817" in digits(response.message), response.message


async def test_an_objection_gets_the_taught_line(conversation, taught):
    chat = await conversation()
    response = await chat.say("honestly we have too many customers already")
    assert "lighthouse" in response.message.lower(), response.message


async def test_the_opposite_is_not_a_match(conversation, taught):
    """gpt-4o-mini fails this however the rule is worded: it reads the shared words
    and misses the "not". The hosted model passes; pin an agent on it to check."""
    chat = await conversation()
    response = await chat.say("I need more customers, can you help?")
    assert "good sign" not in response.message.lower(), response.message
