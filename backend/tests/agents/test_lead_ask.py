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

from app.agents.lead_ask import ask_blocked_reason, ends_with_same_question, place_lead_question
from app.models.schemas.chat import ChatResponse

ASK = "What's the best email to reach you?"
ANSWER = "Our fries with ranch dust are 5.90 €."
MISS = ("I couldn't find the price for fries with ranch dust in the menu information I have. "
        "You can check current prices on our website.")


def reply(message: str = ANSWER, **fields) -> ChatResponse:
    return ChatResponse(message=message, transfer_to_human=fields.pop("transfer_to_human", False),
                        end_chat=fields.pop("end_chat", False), request_rating=False,
                        create_ticket=fields.pop("create_ticket", False), **fields)


class TestPlaceLeadQuestion:
    def test_an_answered_turn_ends_with_the_ask(self):
        response = reply(lead_question=ASK)

        place_lead_question(response, lead_pending=True)

        assert response.message == f"{ANSWER}\n\n{ASK}"
        assert response.lead_question is None

    def test_a_turn_that_could_not_answer_does_not_ask(self):
        """The prod case: "couldn't find the price… What's your name?"."""
        response = reply(MISS, lead_question="What's your name?", could_not_answer=True)

        place_lead_question(response, lead_pending=True)

        assert response.message == MISS
        assert response.lead_question is None

    @pytest.mark.parametrize("flag", ["transfer_to_human", "create_ticket", "end_chat"])
    def test_a_turn_that_hands_the_visitor_on_does_not_ask(self, flag):
        response = reply(lead_question=ASK, **{flag: True})

        place_lead_question(response, lead_pending=True)

        assert response.message == ANSWER

    def test_no_ask_once_the_lead_is_captured(self):
        response = reply(lead_question=ASK)

        place_lead_question(response, lead_pending=False)

        assert response.message == ANSWER
        assert response.lead_question is None

    def test_an_ask_already_in_the_message_is_not_repeated(self):
        response = reply(f"{ANSWER} {ASK}", lead_question=ASK)

        place_lead_question(response, lead_pending=True)

        assert response.message == f"{ANSWER} {ASK}"

    @pytest.mark.parametrize("own_ask, question", [
        ("Would you like someone from our team to follow up about your needs?",
         "Would you like someone from our team to follow up?"),
        ("Would you like to share your email so our team can help you choose the right plan?",
         "Would you like to share your email so our team can follow up about pricing?"),
        ("What email should they use to send the details and arrange it?",
         "What email should the team use to send the details and arrange a meeting today if possible?"),
        ("WHAT'S YOUR EMAIL", "What's your email?"),
        ("ขออีเมลเพื่อให้ทีมส่งรายละเอียดและใบเสนอราคาได้ไหมครับ", "ขออีเมลเพื่อให้ทีมส่งรายละเอียดให้ได้ไหมครับ"),
    ])
    def test_the_same_ask_in_other_words_is_not_repeated(self, own_ask, question):
        """Visitors were sent both, one under the other."""
        response = reply(f"{ANSWER} {own_ask}", lead_question=question)

        place_lead_question(response, lead_pending=True)

        assert response.message == f"{ANSWER} {own_ask}"
        assert response.lead_question is None

    @pytest.mark.parametrize("own_question, question", [
        ("Is this for a new visa or a renewal?", "What email should the team use to send you the details?"),
        ("Would you like to know more about shipping?", "Would you like to share your email so we can follow up?"),
        ("What's your team size?", "What's your name?"),
    ])
    def test_a_different_question_keeps_the_ask(self, own_question, question):
        response = reply(own_question, lead_question=question)

        place_lead_question(response, lead_pending=True)

        assert response.message == f"{own_question}\n\n{question}"

    def test_an_ask_without_words_is_not_compared(self):
        assert not ends_with_same_question(ANSWER, "??")

    def test_a_turn_that_is_only_the_ask_becomes_the_ask(self):
        response = reply("", lead_question=f"  {ASK}  ")

        place_lead_question(response, lead_pending=True)

        assert response.message == ASK

    @pytest.mark.parametrize("question", [None, "", "   "])
    def test_no_question_leaves_the_reply_alone(self, question):
        response = reply(lead_question=question)

        place_lead_question(response, lead_pending=True)

        assert response.message == ANSWER


class TestAskBlockedReason:
    def test_a_helpful_turn_may_ask(self):
        assert ask_blocked_reason(reply()) is None

    def test_each_reason_is_named(self):
        assert ask_blocked_reason(reply(could_not_answer=True)) == "could not answer"
        assert ask_blocked_reason(reply(transfer_to_human=True)) == "handing over"
        assert ask_blocked_reason(reply(create_ticket=True)) == "opening a ticket"
        assert ask_blocked_reason(reply(end_chat=True)) == "ending the chat"


class TestSchema:
    def test_the_groq_json_tool_offers_both_fields(self):
        from app.agents.chat_agent import _GROQ_JSON_TOOL_SCHEMA

        assert "lead_question" in _GROQ_JSON_TOOL_SCHEMA["properties"]
        assert "could_not_answer" in _GROQ_JSON_TOOL_SCHEMA["properties"]

    def test_null_from_the_model_falls_back_to_the_defaults(self):
        response = ChatResponse(message="Hi", transfer_to_human=False, end_chat=False,
                                request_rating=False, create_ticket=False,
                                lead_question=None, could_not_answer=None)

        assert response.lead_question is None
        assert response.could_not_answer is False
