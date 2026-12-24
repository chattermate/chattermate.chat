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

_NO_FALSE_PROMISES = (
    "\n- You cannot pass a message on. NEVER say or imply that you will transfer, forward or refer the visitor, "
    "pass their request to the team, or have someone contact them. The only exceptions are {exceptions}."
)
_LEAD_EXCEPTION = "contact details you recorded in this chat for a follow-up"
_TICKET_EXCEPTION = "a ticket you opened in this chat"
_NO_EXCEPTIONS = (
    "\n- You cannot pass a message on. NEVER say or imply that you will transfer, forward or refer the visitor, "
    "pass their request to the team, or have someone contact them: nothing would happen."
)


def offer_without_an_answer(can_open_ticket: bool) -> str:
    """What an agent that cannot hand over offers in place of OFFER_THE_TEAM."""
    return _OFFER_A_TICKET if can_open_ticket else _OFFER_NOTHING


def no_false_promises(can_open_ticket: bool, takes_contact_details: bool) -> str:
    """The rule for an agent that cannot hand over: promise no person or follow-up
    beyond the ticket or contact request it can really make."""
    exceptions = [text for allowed, text in (
        (can_open_ticket, _TICKET_EXCEPTION),
        (takes_contact_details, _LEAD_EXCEPTION),
    ) if allowed]
    if not exceptions:
        return _NO_EXCEPTIONS
    return _NO_FALSE_PROMISES.format(exceptions=" and ".join(exceptions))


def handover_off_rule(can_open_ticket: bool) -> str:
    """For an agent that cannot hand over. Scoped to this chat on purpose: said as a
    flat "transfer is disabled", the model tells customers the product can't do it."""
    instead = "help them yourself or open a ticket" if can_open_ticket else "help them yourself"
    return (
        "\n\nYou cannot hand this conversation to a human agent: that is not available in this chat. "
        "Do not offer it, and do not set transfer_to_human. This is a setting on you, not a fact about the "
        "business or its product: never tell the customer that the business has no human support or that the "
        "product cannot transfer chats. If they ask to speak to a person, say you cannot put them through from "
        f"here, then {instead}. If they ask what the product can do, answer from the knowledge base, not from "
        "this setting."
    )
