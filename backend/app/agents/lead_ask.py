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

When a lead-capture agent may ask for the visitor's contact details.

The ask belongs in a reply that helped. Told to ask "right after you have
answered their question", models counted "I couldn't find that, try our
website" as an answer and tacked "What's your name?" onto it. So the agent
writes the ask in its own field (lead_question) and says whether the reply
answered (could_not_answer); the code adds the ask to the reply only on a turn
that answered and isn't handing the visitor on.
"""

from app.core.logger import get_logger

logger = get_logger(__name__)

# Replaces the old "a great time is right after you have answered" opener.
LEAD_ASK_INTRO = (
    "\n\nLEAD CAPTURE (IMPORTANT): This is a lead-generation agent — collecting the visitor's "
    "contact details is a primary goal. Help and deliver value first, then ask for their details "
    "at a natural moment, conversationally and one detail at a time."
    " WHEN TO ASK: only in a reply that actually answered the visitor's question or gave them "
    "something useful. NEVER ask in a reply where you say you don't know, couldn't find it or "
    "don't have that information, or point them to a website, a phone number or the team because "
    "you had no answer: set could_not_answer=true on that reply, just help as best you can, and "
    "ask in a later reply that does answer. Never ask on the very first message."
    " HOW TO ASK: write the question that asks for a contact detail (or for consent to be "
    "contacted) in lead_question, NOT in message. It is added to the end of your reply for you, "
    "and left out of a reply that could not answer. When you ask, do not also end message with a "
    "question of your own (such as 'anything else?'). Leave lead_question empty when you are not "
    "asking."
)

LEAD_ASK_OPTIONAL_TIMING = (
    " Ask for these optional details while collecting — do not skip straight to recording after "
    "only getting the email."
)

# In place of the normal end-chat rules while a lead is pending: those would let
# the model say goodbye before ever asking.
_ASK_BEFORE_ENDING = (
    " You have NOT yet collected this visitor's contact "
    "details, so do NOT set end_chat=true yet — not even if the conversation seems to be "
    "wrapping up or the visitor says \"thank you\", \"thanks\", \"bye\", or \"that's all\". "
    "If the visitor is wrapping up and you have not asked yet, reply by asking for their "
    "contact details now (see LEAD CAPTURE above) instead of ending. You may set end_chat=true "
    "ONLY after you have recorded their details (request_lead_capture=true) OR they have clearly "
    "declined to share them. When you do end, also generate a closing message in the message "
    "field, e.g: Thank you for your time. Have a great day!"
)
LEAD_END_CHAT = "\nEND CHAT (lead-capture pending):" + _ASK_BEFORE_ENDING

# The same, but the business's own instructions decide. The lead rules sit after
# them and outside their fence, so an agent told "never ask for an email unless
# they want a demo" asked everyone at goodbye. A clause added after LEAD_END_CHAT
# didn't help: the limit has to be part of the rule (AGENT_LEAD_DEFERS_TO_INSTRUCTIONS).
LEAD_END_CHAT_BY_INSTRUCTIONS = (
    "\nTHE BUSINESS DECIDES WHEN TO ASK: before you ask for a name, an email, a phone number or consent to be "
    "contacted, check your instructions above. If they say never to ask, or to ask only in some case (such as "
    "after a demo request) that has not happened, do NOT ask, at any point and in any field of your response. This "
    "wins over every LEAD CAPTURE rule. Once that case happens, ask right away. If they say nothing about it, "
    "LEAD CAPTURE applies in full: ask in the first reply it allows."
    "\nEND CHAT when your instructions do not let you ask, as above: say goodbye and set end_chat=true, without "
    "asking for anything."
    "\nEND CHAT in every other case (lead-capture pending):" + _ASK_BEFORE_ENDING
)


def ask_blocked_reason(response) -> str | None:
    """Why this reply must not carry a lead ask, or None when it may."""
    if getattr(response, 'could_not_answer', False):
        return "could not answer"
    if response.transfer_to_human:
        return "handing over"
    if response.create_ticket:
        return "opening a ticket"
    if response.end_chat:
        return "ending the chat"
    return None


def place_lead_question(response, lead_pending: bool) -> None:
    """Add the agent's lead question to the end of its reply, or drop it.

    The question is kept only while a lead is still pending and the reply
    helped (see ask_blocked_reason). lead_question is cleared either way: it
    is never stored or shown on its own.
    """
    question = (getattr(response, 'lead_question', None) or "").strip()
    response.lead_question = None
    if not question:
        return
    if not lead_pending:
        logger.debug("Dropping lead question: no lead pending")
        return
    reason = ask_blocked_reason(response)
    if reason:
        logger.info(f"Dropping lead question on a turn that is {reason}")
        return
    message = (response.message or "").rstrip()
    if question in message:
        return
    response.message = f"{message}\n\n{question}" if message else question
