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

# Last word of the lead rules, end-of-chat ones included: they sit after the
# business's own instructions and outside their fence, so an agent told "only ask
# for an email once they want a demo" asked everyone (AGENT_LEAD_DEFERS_TO_INSTRUCTIONS)
LEAD_DEFERS_TO_INSTRUCTIONS = (
    "\nIf your instructions above say when, whether or how to ask for a name, an email, a phone "
    "number or other contact details, they win over the LEAD CAPTURE and END CHAT rules: ask only "
    "when they allow it, and when they do not, never ask and end the chat normally."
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
