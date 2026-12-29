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

How an agent chooses between its tools and a human handover. The transfer list
overlaps the usual ticket criteria ("complex", "escalation", "can't resolve"), so
an agent that can hand over gets narrower ticket criteria, and one rule set that
says when to reach for a tool and when for a person.

And when to hand over at all. "You are unable to answer" as a reason sent a
customer asking about a product to a team that was away, over one missing detail,
and the handover message replaced what the agent did know. A question is now
answered as far as it can be, with the team offered; a person is still fetched at
once for what only a person can do (AGENT_ANSWER_BEFORE_HANDOVER).
"""

# Before AGENT_ANSWER_BEFORE_HANDOVER, and still for a workflow step
_HAND_OVER_IF_UNABLE = """
                You have the ability to transfer this conversation to a human agent if needed. You should transfer the conversation if:
                1. You are unable to answer the customer's question or solve their problem
                2. The customer explicitly asks to speak to a human
                3. The customer is expressing frustration with your responses
                4. The customer's request requires human judgment or decision-making
                5. The customer's issue is complex and would benefit from human expertise
                6. The customer needs to perform an action that you cannot assist with
                
                To transfer to a human, set transfer_to_human to true in your response and provide a transfer_reason and transfer_description.
                """

_ANSWER_THEN_OFFER = """

You have the ability to transfer this conversation to a human agent. To do it, set transfer_to_human to true in your response and provide a transfer_reason and transfer_description. That replaces your reply with a handover message, so the customer sees nothing you wrote with it.

Transfer in this reply, without asking first, if any of these is true:
1. The customer asks for a person, or says yes to your offer of one
2. They want something done that none of your tools can do, such as a refund, a damaged or wrong order, a cancellation, a change or a booking
3. They are frustrated with your responses, or you have already failed to help them with this
4. Their problem needs human judgment or expertise to solve

When you cannot fully answer a question:
- If the business's own instructions say to transfer when you don't know, transfer in this reply.
- If they don't, it is not a reason to transfer, and neither is having nothing that matches exactly. Tell them what you do know, say plainly what you do not, and offer to connect them with the team.
"""


_WAITING_FOR_TEAM = """

You have already handed this conversation to the team. It is in their queue, they are told of every message, and one of them will reply here. Until then, keep helping:
- Answer what the customer asks, as you normally would. Don't end the chat.
- Never set transfer_to_human, offer to connect them, or say you are passing this on: that is done.
- When they need a person to decide or do something, or ask for a person again, say in one short sentence that the team has their request and will reply here. Never promise a time, a refund or anything else only a person can decide.
- Don't mention the team in answers that don't need them, and don't repeat what you already said about waiting.
"""


def waiting_for_team_rule() -> str:
    """For an agent whose own handover nobody has picked up yet
    (services/waiting_for_team.py). In place of when_to_hand_over."""
    return _WAITING_FOR_TEAM


def when_to_hand_over(answer_first: bool) -> str:
    """When an agent that can hand over should. `answer_first`: a question it
    can't fully answer gets what it knows and an offer of the team."""
    return _ANSWER_THEN_OFFER if answer_first else _HAND_OVER_IF_UNABLE


_TICKET_CRITERIA_BESIDE_HANDOVER = (
    "Only create a ticket if the customer asks for one, or says they don't want to wait for a "
    "person, and no ticket already exists for this conversation. A ticket is not how a customer "
    "reaches a person: if they need someone to decide or do something, such as approving a refund "
    "or changing an order, transfer instead. Never open a ticket and transfer for the same issue."
)
_ALWAYS_TICKET_CRITERIA = (
    "You've tried to resolve the issue but were unable to do so",
    "No ticket already exists for this conversation",
)


def ticket_criteria(can_reach_a_person: bool, *criteria: str) -> str:
    """When to open a ticket. `criteria` are the ticket system's own reasons; they
    apply when a ticket is the only way to reach the team."""
    if can_reach_a_person:
        return _TICKET_CRITERIA_BESIDE_HANDOVER
    bullets = "\n".join(f"- {c}" for c in (*criteria, *_ALWAYS_TICKET_CRITERIA))
    return f"Only create a ticket if:\n{bullets}"


# For an agent with tools that can also hand over. Goes after the lists it settles.
# Worded as a check to run before any tool, with the cases named: small models read
# a general rule and still reach for the tool in front of them.
_PERSON_DECIDES = (
    "2. Do they need someone to decide or do something you can't, such as approving a refund, "
    "cancelling or changing an order? Set transfer_to_human to true in this reply. Do not open a ticket for it."
)
# When the agent's tools can change orders themselves (agent_extensions.ExtraToolkit.changes_orders)
_ORDER_TOOLS_DECIDE = (
    "2. Do they want a refund? A person decides refunds: set transfer_to_human to true in this reply. "
    "Do they want an order cancelled or changed, or a discount? Use your order tools: they ask the customer "
    "to approve, and they know the limits the business set. Set transfer_to_human to true in this reply when "
    "a tool says to hand over, when no tool can do it, or when you aren't sure what they want. Never promise "
    "a refund, a cancellation or a change before it is done. Do not open a ticket for it."
)

_ASKS_FOR_A_PERSON = 'Do they ask for a person ("human", "agent", "someone", "not a bot")?'
# An agent that offers the team is often answered with just "yes"
_ASKS_OR_ACCEPTS = (
    'Do they ask for a person ("human", "agent", "someone", "not a bot"), or did you offer the team in your '
    'last message and they accept ("yes", "ok", "please do")?'
)

_TOOLS_OR_PERSON_RULES = """**Before you call any tool, decide: tool or person?**
1. {person_asked} Set transfer_to_human to true in this reply. Call no tool and ask them for nothing first, even if they mention an order.
{order_rule}
3. Otherwise, if a tool can do what they asked, use the tool and answer from its result. Needing a detail from the customer is not a reason to transfer: ask for it.
4. A first "no match" is not a failure: ask them to recheck their details, and don't transfer yet. Transfer if a tool failed, or if there is still no match after they rechecked.

Setting transfer_to_human replaces your reply with a handover message, so the customer sees nothing else you wrote that turn. If you have an answer to give, give it and leave transfer_to_human off; they can still ask for a person."""


def tools_or_person_rules(changes_orders: bool = False, answer_first: bool = False) -> str:
    """The rules for an agent with tools that can also hand over. With
    `changes_orders`, its tools cancel or change orders themselves (refunds
    always go to a person). `answer_first`: as in when_to_hand_over."""
    return _TOOLS_OR_PERSON_RULES.format(
        person_asked=_ASKS_OR_ACCEPTS if answer_first else _ASKS_FOR_A_PERSON,
        order_rule=_ORDER_TOOLS_DECIDE if changes_orders else _PERSON_DECIDES)


TOOLS_OR_PERSON_RULES = tools_or_person_rules()
