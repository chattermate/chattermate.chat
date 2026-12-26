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

One re-ask for the turn's structured fields after a plain-text reply.

On the json-tool output path (see app.agents.structured_output) a model can
end its turn with plain text instead of calling the `json` tool. Small local
models (qwen2.5:7b on Ollama) do this often, and on exactly the turns that
matter: "let me speak to a person" gets a friendly "I'll connect you" with no
transfer_to_human, so the handover never happens. Keeping only the text loses
the turn's actions.

So we ask once more, in a separate short run with no history and only one
tool: here is the visitor's message and the reply you wrote; record it. The model decides the actions (no keyword lists), the
reply text stays exactly what it wrote, and only the action fields are taken.
"""

import asyncio
import re
from typing import Callable, Optional

from app.agents.structured_output import build_groq_json_tool, lenient_json_load
from app.core.logger import get_logger
from app.utils.log_safety import provider_error

logger = get_logger(__name__)

# The fields a re-ask may set. Lead capture, tickets and the rest have their
# own consent and setup rules that live in the full prompt, so they stay with
# the main run.
_TRANSFER_FIELDS = ("transfer_to_human", "transfer_reason", "transfer_description")
_END_CHAT_FIELDS = ("end_chat", "end_chat_reason", "end_chat_description")

# Not `json`: in this short re-ask, Ollama 0.40 often returned an empty turn
# for a qwen2.5 call to a tool of that name and parsed the same call to
# `record_turn`. (The main chat run showed no difference by name, so its tool
# stays `json`, Groq's convention.)
TOOL_NAME = "record_turn"

_BASE_RULES = (
    f"You record a customer-support assistant's finished turn as one call to the `{TOOL_NAME}` tool. "
    f"Call the `{TOOL_NAME}` tool exactly once. "
    "Copy the assistant's reply into `message` word for word."
)
_TRANSFER_RULE = (
    "Set transfer_to_human=true, with a transfer_reason, when the visitor asks to talk to a "
    "person, a human or the team, or the reply says they are being connected to one."
)
_END_CHAT_RULE = (
    "Set end_chat=true only when the visitor says goodbye or says they need nothing more."
)


def repair_schema(full_schema: dict, can_transfer: bool, can_end_chat: bool) -> dict:
    """The chat `json` tool schema cut down to the message and the fields a
    re-ask may set: transfer only when this agent can reach a person, end_chat
    only when nothing (such as a pending lead capture) has to happen first."""
    keep = (("message",) + (_TRANSFER_FIELDS if can_transfer else ())
            + (_END_CHAT_FIELDS if can_end_chat else ()))
    props = full_schema["properties"]
    return {
        **full_schema,
        "properties": {name: props[name] for name in keep if name in props},
    }


def repair_instructions(can_transfer: bool, can_end_chat: bool) -> str:
    rules = [_BASE_RULES]
    if can_transfer:
        rules.append(_TRANSFER_RULE)
    if can_end_chat:
        rules.append(_END_CHAT_RULE)
    rules.append("Leave every other field unset.")
    return " ".join(rules)


def repair_prompt(visitor_message: str, draft_reply: str) -> str:
    return f"Visitor's message:\n{visitor_message}\n\nAssistant's reply:\n{draft_reply}"


def last_visitor_message(response) -> Optional[str]:
    """The newest user message the run saw (the visitor's turn)."""
    for msg in reversed(getattr(response, "messages", None) or []):
        if getattr(msg, "role", None) != "user":
            continue
        content = getattr(msg, "content", None)
        if isinstance(content, str) and content.strip():
            return content.strip()
    return None


_WORDS = re.compile(r"[A-Za-z_]+")
_JSON_LITERALS = {"true", "false", "null"}


def is_field_residue(text: Optional[str], schema: dict) -> bool:
    """True when a "reply" is only the tool's field names and JSON scraps
    (`transfer_to_human:`), i.e. the model started writing the call as text and
    stopped. That is never something to show a visitor."""
    words = _WORDS.findall(text or "")
    if not words:
        return False
    names = set(schema.get("properties", {}))
    return all(word in names or word.lower() in _JSON_LITERALS for word in words)


def _with_implied_flags(fields: dict) -> dict:
    """A reason with no flag means the flag: the model filled transfer_reason
    (or end_chat_reason) and left transfer_to_human (end_chat) unset."""
    for flag, reason in (("transfer_to_human", "transfer_reason"), ("end_chat", "end_chat_reason")):
        if fields.get(flag) is None and fields.get(reason):
            fields = {**fields, flag: True}
    return fields


def _fields_from_text(text: str) -> Optional[dict]:
    """A model that still answers in text may have written the call's
    arguments as JSON."""
    parsed = lenient_json_load(text)
    return parsed if isinstance(parsed, dict) else None


async def ask_for_json_tool(
    make_model: Callable,
    full_schema: dict,
    visitor_message: str,
    draft_reply: str,
    *,
    can_transfer: bool,
    can_end_chat: bool,
    timeout: float,
) -> Optional[dict]:
    """Run the one re-ask. Returns the action fields the model set (never
    `message`: the caller keeps the reply it already has), or None when the
    re-ask failed or the model still didn't use the tool."""
    from agno.agent import Agent

    capture: dict = {}
    schema = repair_schema(full_schema, can_transfer, can_end_chat)
    model = make_model()
    # Bookkeeping, not writing: the same turn should give the same fields
    # (reasoning models reject temperature, so they keep their default)
    if hasattr(model, "temperature") and getattr(model, "reasoning_effort", None) is None:
        model.temperature = 0
    agent = Agent(
        model=model,
        tools=[build_groq_json_tool(capture, schema, "Record the assistant's finished turn.", name=TOOL_NAME)],
        instructions=repair_instructions(can_transfer, can_end_chat),
        markdown=False,
        system_message_role="system",
        user_message_role="user",
    )
    try:
        run = await asyncio.wait_for(agent.arun(repair_prompt(visitor_message, draft_reply)), timeout=timeout)
    except Exception as e:  # a failed re-ask must never fail the turn
        logger.warning(f"json-tool re-ask failed: {type(e).__name__}: {provider_error(e)}")
        return None

    fields = dict(capture) or _fields_from_text(getattr(run, "content", None) or "")
    if not fields:
        logger.warning("json-tool re-ask: the model answered without calling the tool")
        return None
    allowed = set(schema["properties"]) - {"message"}
    return _with_implied_flags({name: value for name, value in fields.items() if name in allowed})
