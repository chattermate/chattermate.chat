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

What an agent may say about reaching the team. The accuracy rules told every
agent to "offer to connect the visitor with the team" when it lacks a detail,
even one that cannot hand a chat over, so visitors were promised a person who
never came. What it may offer now follows what this agent can really do
(AGENT_OFFER_TEAM_ONLY_IF_REACHABLE).
"""

OFFER_THE_TEAM = "offer to connect the visitor with the team"
_OFFER_A_TICKET = "offer to open a ticket"
_OFFER_NOTHING = "give a contact detail for the business if those sources have one"
# In place of OFFER_THE_TEAM once the chat is in the team's queue
TEAM_WILL_CONFIRM = "say the team can confirm it when they reply here"

_NO_FALSE_PROMISES = (
    "\n- You cannot pass a message on. NEVER say or imply that you will transfer, forward or refer the visitor, "
    "pass their request to the team, or have someone contact them{unless}."
)
_NOTHING_HAPPENS = ": nothing would happen"
_AFTER_A_TICKET = "you have opened a ticket in this chat"
_AFTER_CONTACT_DETAILS = "you have recorded their contact details in this chat"
_AFTER_A_TOOL = "a tool you used in this chat has really arranged it"


def offer_without_an_answer(can_open_ticket: bool) -> str:
    """What an agent that cannot hand over offers in place of OFFER_THE_TEAM."""
    return _OFFER_A_TICKET if can_open_ticket else _OFFER_NOTHING


def no_false_promises(can_open_ticket: bool, takes_contact_details: bool, has_other_tools: bool = False) -> str:
    """The rule for an agent that cannot hand over: promise no person or follow-up
    beyond the ticket, the contact request or the tool call (a booked demo) it can
    really make."""
    really_done = [text for allowed, text in (
        (can_open_ticket, _AFTER_A_TICKET),
        (takes_contact_details, _AFTER_CONTACT_DETAILS),
        (has_other_tools, _AFTER_A_TOOL),
    ) if allowed]
    unless = f", until {' or '.join(really_done)}" if really_done else _NOTHING_HAPPENS
    return _NO_FALSE_PROMISES.format(unless=unless)


def handover_off_rule(can_open_ticket: bool, takes_contact_details: bool) -> str:
    """For an agent that cannot hand over. Scoped to this chat on purpose: said as a
    flat "transfer is disabled", the model tells customers the product can't do it."""
    ways_on = ["help them yourself"]
    if can_open_ticket:
        ways_on.append("open a ticket")
    if takes_contact_details:
        # Asking for a person, a call or a demo is the clearest lead there is
        ways_on.append("ask for their contact details (LEAD CAPTURE) so the business can follow up")
    return (
        "\n\nYou cannot hand this conversation to a human agent: that is not available in this chat. "
        "Do not offer it, and do not set transfer_to_human. This is a setting on you, not a fact about the "
        "business or its product: never tell the customer that the business has no human support or that the "
        "product cannot transfer chats. If they ask for a person, a call or a demo, say you cannot put them "
        f"through from here, then {' or '.join(ways_on)}. If they ask what the product can do, answer from the "
        "knowledge base, not from this setting."
    )
