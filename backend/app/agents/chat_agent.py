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

import time
import traceback
from typing import Optional, Type
from pydantic import ValidationError
from agno.agent import Agent
from app.utils.agno_utils import create_model
from app.core.logger import get_logger
from app.core.model_catalog import DEFAULT_CHATTERMATE_MODEL, min_output_tokens, structured_output_via_tool
from app.channels.constants import MessageSource, is_widget_channel
from app.agents import agent_extensions
from app.services import reply_ui
from app.services.reply_ui import TurnEvents
from app.services.handover_payload import handover_payload
from app.services.widget_answers import widget_choices
from app.tools.knowledge_search_byagent import KnowledgeSearchByAgent
from app.tools.mcp_manager import ChatAgentMCPMixin
from app.database import get_db, SessionLocal, engine, release_connection
from app.agents.choice_prompt import choice_instructions
from app.channels.interactive_limits import InteractiveLimits
from app.agents.encrypted_storage import EncryptedPostgresAgentStorage
from app.agents.history_memory import BoundedHistoryMemory, run_with_overflow_recovery
from app.agents.host_actions.turns import fill_results, paused_run_tools, paused_turn
from app.repositories.chat import ChatRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.repositories.group import GroupRepository
from app.services.feature_gate import LEAD_CAPTURE_FEATURE, plan_feature_on
from app.services import widget_plan
from app.services.widget_plan import MY_ORDERS_FEATURE, SHOP_IN_CHAT_FEATURE
from app.services.widget_identity import trusts_identity_in_session
from app.models.session_to_agent import SessionStatus
from app.models.schemas.chat import ChannelChatResponse, ChatResponse, LeadExtraField, TransferReasonType, EndChatReasonType
from app.core.config import settings
from app.agents.structured_output import (
    build_groq_json_tool,
    lenient_json_load,
    salvage_groq_json_error,
)
from app.agents.transfer_agent import get_agent_availability_response
from app.agents.channel_products import with_product_list
from app.agents.handover_prompt import ticket_criteria, tools_or_person_rules, waiting_for_team_rule, when_to_hand_over
from app.agents.json_tool_repair import ask_for_json_tool, is_field_residue, last_visitor_message
from app.agents.lead_ask import (
    LEAD_ASK_INTRO, LEAD_ASK_OPTIONAL_TIMING, LEAD_END_CHAT, LEAD_END_CHAT_BY_INSTRUCTIONS, place_lead_question)
from app.agents.lead_fields import LEAD_EXTRA_INSTRUCTION, describe_lead_field, has_custom_fields
from app.agents.lead_given import GIVEN_MESSAGES_READ, given_number_note
from app.agents.reach_the_team import (
    OFFER_THE_TEAM, TEAM_WILL_CONFIRM, handover_off_rule, no_false_promises, offer_without_an_answer,
)
from app.agents.taught_answers_prompt import SEARCH_NOT_NEEDED, taught_answers_prompt
from app.agents.guardrail_policy import (
    GuardrailContext,
    apply_guardrail_policy,
    guardrail_scope_prompt,
    wrap_operator_block,
)
from app.utils.guardrail_runtime import BLOCK_REPLY, Surface, check_inbound, check_output
from app.services.chat_notifications import WAITING_CHAT_TITLE
from app.services.handover_team import handover_people, staffed_groups
from app.services.notifications import ChatNotificationEvent, notify_chat_event
from app.services.notice_language import in_customer_language
from app.services.waiting_for_team import QUEUED_FOR_HUMAN_NOTICE, ai_answers_while_waiting
from datetime import datetime
from app.repositories.jira import JiraRepository
from app.tools.jira_toolkit import JiraTools
from app.tools.shopify_toolkit import ShopifyTools
from app.utils.log_safety import error_outline, error_trace, provider_error
from app.utils.response_parser import GENERIC_ERROR_MESSAGE, parse_response_content
from app.repositories.agent_shopify_config_repository import AgentShopifyConfigRepository
from app.repositories.taught_answer import TaughtAnswerRepository
import re
import asyncio
import json

logger = get_logger(__name__)

# Appended to the knowledge tool's "share URLs" rule, so an agent whose
# instructions forbid links follows them (AGENT_LINKS_DEFER_TO_INSTRUCTIONS)
LINKS_DEFER_TO_INSTRUCTIONS = (
    " If your instructions above say not to share links, URLs or web addresses, they win over this: "
    "share none, not even pages from this business's own website, and describe the page in words instead."
)

# ---------------------------------------------------------------------------
# Groq structured-output tool
#
# Groq's API rejects response_format (JSON mode) whenever tools are present
# ("json mode cannot be combined with tool/function calling"), so agno's
# structured-output path degrades to prompt-only JSON — which GPT-OSS/Llama drift
# away from (emitting the fields as prose), losing end_chat and lead capture.
#
# GPT-OSS's native structured-output convention on Groq IS a tool call named
# `json`. So instead of response_format we register a real `json` tool whose
# parameters are the ChatResponse fields and mark it stop_after_tool_call — the
# model reliably calls it (even right after a knowledge search) and we read the
# final ChatResponse straight from its validated arguments. OpenAI/Anthropic/etc.
# keep using agno's native response_model path untouched.
# ---------------------------------------------------------------------------
_GROQ_JSON_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string", "description": "The reply text shown to the visitor."},
        "transfer_to_human": {"type": ["boolean", "null"]},
        "transfer_reason": {"type": ["string", "null"],
                            "enum": [*[t.value for t in TransferReasonType], None]},
        "transfer_description": {"type": ["string", "null"]},
        "end_chat": {"type": ["boolean", "null"], "description": "true when the conversation is over (goodbye / task complete)."},
        "end_chat_reason": {"type": ["string", "null"],
                            "enum": [*[e.value for e in EndChatReasonType], None]},
        "end_chat_description": {"type": ["string", "null"]},
        "request_rating": {"type": ["boolean", "null"]},
        "create_ticket": {"type": ["boolean", "null"]},
        "request_lead_capture": {"type": ["boolean", "null"], "description": "true once a valid email is collected (and consent, if required)."},
        "lead_email": {"type": ["string", "null"]},
        "lead_name": {"type": ["string", "null"]},
        "lead_company": {"type": ["string", "null"]},
        "lead_phone": {"type": ["string", "null"]},
        "lead_extra": {
            "type": ["array", "null"],
            "description": ChatResponse.model_fields["lead_extra"].description,
            "items": {**LeadExtraField.model_json_schema(), "additionalProperties": False},
        },
        "lead_summary": {"type": ["string", "null"]},
        "lead_consent": {"type": ["boolean", "null"]},
        "lead_question": {"type": ["string", "null"], "description": ChatResponse.model_fields["lead_question"].description},
        "could_not_answer": {"type": ["boolean", "null"], "description": ChatResponse.model_fields["could_not_answer"].description},
        "request_contact": {"type": ["boolean", "null"]},
    },
    "required": ["message"],
    "additionalProperties": False,
}

# json-tool path, after the output rule: small local models (qwen2.5:7b on
# Ollama) almost never searched once they could see the full system prompt
# (1 in 18 questions) and answered prices and hours from memory, wrongly. The
# general knowledge prompt sits mid-prompt and says "only use the tool if
# required"; this firmer rule, last in the prompt, brought it to 12 in 12.
_SEARCH_FIRST_INSTRUCTION = (
    "\n\nBefore you answer any question about the business, its products, services, prices, "
    "opening hours or policies, call the `search_knowledge_base` tool and answer only from what "
    "it returns. Skip the search only for a greeting or small talk. Never answer such a question "
    "from memory."
)

_GROQ_JSON_INSTRUCTION = (
    "\n\nCRITICAL OUTPUT RULE: You MUST end every single turn by calling the `json` tool "
    "with your final structured reply. Never write the reply as plain text and never put the "
    "JSON in your message — always deliver it through the `json` tool call, after any searching. "
    "Put the visitor-facing reply in `message`. Set `end_chat`=true when the conversation is "
    "ending. Set `request_lead_capture`=true and fill `lead_email` as soon as the visitor shares "
    "a valid email (and `lead_consent`=true once they agree to be contacted)."
)


# Added to the tool schema only for agents offered choices (see ChannelChatResponse)
_GROQ_QUICK_REPLIES_PROPERTY = {
    "type": ["array", "null"], "items": {"type": "string"},
    "description": ChannelChatResponse.model_fields["quick_replies"].description,
}


def build_groq_response_tool(capture: dict, offer_choices: bool = False):
    """Return an agno `json` tool that captures the final structured turn into `capture`.

    `capture` is mutated in place with the model's tool-call arguments; the caller reads
    it after `agent.arun()` and builds the ChatResponse from it.
    """
    schema = _GROQ_JSON_TOOL_SCHEMA
    if offer_choices:
        schema = {**schema, "properties": {**schema["properties"],
                                           "quick_replies": _GROQ_QUICK_REPLIES_PROPERTY}}
    return build_groq_json_tool(
        capture,
        schema,
        description="Return your final structured reply to the visitor. Call this exactly once to end the turn, after any searching.",
    )


# Shared implementations live in app.agents.structured_output (also used by the
# FAQ generator); keep the private aliases so existing call sites and tests
# don't churn.
_lenient_json_load = lenient_json_load
_salvage_groq_json_error = salvage_groq_json_error


def _build_chat_response_from_capture(capture: dict,
                                      model: Type[ChatResponse] = ChatResponse) -> ChatResponse:
    """Build a ChatResponse from the Groq `json` tool arguments.

    Drops None values so ChatResponse's own field defaults apply (the model may
    emit explicit nulls for optional fields), then lets pydantic validate/coerce
    (e.g. enum reasons). Falls back to a plain message on validation failure.
    """
    cleaned = {k: v for k, v in capture.items() if v is not None}
    try:
        return model(**cleaned)
    except ValidationError as e:
        # Drop only the fields that failed (e.g. a reason outside the enum), so
        # one bad value doesn't cost the turn its transfer or end_chat.
        bad = {err["loc"][0] for err in e.errors() if err.get("loc")}
        logger.warning(f"json-tool args failed validation; dropping {sorted(map(str, bad))}: {error_outline(e)}")
        try:
            return model(**{k: v for k, v in cleaned.items() if k not in bad})
        except Exception as e2:
            logger.error(f"Groq json-tool args failed ChatResponse validation: {error_outline(e2)}; fields={sorted(cleaned)}")
    except Exception as e:
        logger.error(f"Groq json-tool args failed ChatResponse validation: {error_outline(e)}; fields={sorted(cleaned)}")
    return ChatResponse(message=str(cleaned.get("message") or "").strip() or "No response generated")


def drop_stale_choices(response_content: ChatResponse, model_message: str) -> None:
    """Choices belong to the reply the model wrote: not to a canned
    replacement (the empty-turn fallback or the output guardrail swapped the
    message), nor to a goodbye."""
    if not isinstance(response_content, ChannelChatResponse):
        return
    if response_content.message != model_message or response_content.end_chat:
        response_content.quick_replies = None


# Upper bound for the json-tool re-ask (see _recover_without_json_tool), and
# the least time left in the turn worth starting one with
_REASK_TIMEOUT_SECONDS = 120
_REASK_MIN_SECONDS = 10

_EMPTY_TURN_FALLBACK = (
    "I'm sorry, I didn't quite catch that. Could you rephrase or give me a bit more detail?"
)


def ensure_nonempty_message(response_content: ChatResponse) -> ChatResponse:
    """Guarantee a user-facing message for a turn that produced none.

    A model can end a turn with no message and no action — e.g. Groq stopping
    after a tool call without emitting the final structured response. Downstream,
    the widget only emits when message is non-empty (widget_chat), so an empty
    turn is silently dropped and the typing indicator hangs forever. When there
    is genuinely nothing to say and nothing to do, substitute a graceful reply
    so the turn always completes. Turns that carry an action (transfer, end,
    rating, ticket, contact/lead capture, shopify) are left untouched — their
    own handlers own the message.
    """
    if (response_content.message or "").strip():
        return response_content
    has_action = any([
        response_content.transfer_to_human,
        response_content.end_chat,
        response_content.request_rating,
        response_content.create_ticket,
        getattr(response_content, 'request_contact', False),
        getattr(response_content, 'request_lead_capture', False),
        getattr(response_content, 'shopify_output', None),
    ])
    if not has_action:
        logger.warning("Empty model turn with no action — using fallback reply so the chat unblocks")
        response_content.message = _EMPTY_TURN_FALLBACK
    return response_content


def _salvage_groq_answer_text(response) -> str | None:
    """The last assistant text produced during the run.

    When Groq ends a turn without calling the `json` tool, its answer often
    still exists as the final assistant message even though response.content is
    empty (reasoning models leave `content` blank). Recover that text; skip the
    tool-call turns (empty content) and never surface reasoning_content, which
    is the model's internal chain-of-thought, not a visitor reply.
    """
    messages = getattr(response, 'messages', None) or []
    for msg in reversed(messages):
        if getattr(msg, 'role', None) != 'assistant':
            continue
        content = getattr(msg, 'content', None)
        if isinstance(content, str) and content.strip():
            return content.strip()
    return None


def recover_groq_no_capture(response) -> ChatResponse:
    """json-tool path only: the model finished without calling the `json` tool, so
    the structured capture is empty. Recover the assistant's own answer text
    (which parse_response_content misses because it reads only response.content).
    Falls back to the normal parse — and then ensure_nonempty_message — when
    there is genuinely nothing to recover. Never reached for providers using
    agno's native structured output (OpenAI/Anthropic)."""
    salvaged = _salvage_groq_answer_text(response)
    if salvaged:
        logger.warning("Model ended without the `json` tool; recovered the assistant's answer text")
        return parse_response_content(salvaged)
    logger.warning("Model ended without the `json` tool and produced no answer text")
    return parse_response_content(response)


# Add a function to remove URLs from message content
def remove_urls_from_message(message: str) -> str:
    """Remove URLs from message text, but preserve markdown image URLs"""
    if not message:
        return message
    
    # Don't remove URLs from markdown images: ![alt](url)
    # We'll replace other URLs but skip those in image markdown
    
    # Pattern to match markdown images: ![...](url)
    image_pattern = r'!\[[^\]]*\]\(([^)]+)\)'
    
    # Find all markdown images and temporarily replace them with placeholders
    images = []
    def save_image(match):
        images.append(match.group(0))
        return f'__IMAGE_PLACEHOLDER_{len(images)-1}__'
    
    message = re.sub(image_pattern, save_image, message)
    
    # Now remove other URLs
    url_pattern = r'https?://[^\s\)\]"]+'
    message = re.sub(url_pattern, '[link removed]', message)
    
    # Restore markdown images
    for i, image in enumerate(images):
        message = message.replace(f'__IMAGE_PLACEHOLDER_{i}__', image)
    
    return message

def enrich_shopify_response(response_content: ChatResponse, session_id: str, fallback_cache_key: str = None) -> ChatResponse:
    """
    Enrich ChatResponse by converting ShopifyOutputDataLLM to ShopifyOutputData with full product data from Redis.

    This function:
    1. Takes ChatResponse with shopify_output (ShopifyOutputDataLLM - no products)
    2. Retrieves full products from Redis using product_cache_key
    3. Converts to ShopifyOutputData (with products) for socket/frontend

    The cache key is preferred from the LLM's structured shopify_output, but falls back
    to `fallback_cache_key` (the deterministic key the toolkit recorded when a product
    tool actually ran this turn). This makes product attachment reliable even when the
    LLM forgets to emit shopify_output / echo the key — the common failure mode.

    Args:
        response_content: The ChatResponse object from the LLM
        session_id: The current session ID (for logging)
        fallback_cache_key: Redis key recorded by the toolkit this turn, used when the
            LLM did not provide a usable product_cache_key.

    Returns:
        Enriched ChatResponse with shopify_output converted to ShopifyOutputData
    """
    from app.core.redis import get_redis
    from app.models.schemas.chat import ShopifyOutputData

    # Prefer the toolkit's recorded key — it is authoritative for the products actually
    # fetched this turn. The LLM's echoed key is only used when no tool ran this turn
    # (e.g. paginating a prior result). This makes attachment reliable regardless of
    # whether the LLM remembered to emit shopify_output.
    llm_product_ids = getattr(response_content.shopify_output, 'product_ids', None) if response_content.shopify_output else None
    if fallback_cache_key:
        cache_key = fallback_cache_key
        if not (response_content.shopify_output and getattr(response_content.shopify_output, 'product_cache_key', None)):
            logger.info(f"LLM omitted shopify_output; attaching products via toolkit fallback key for session {session_id}")
    elif response_content.shopify_output and getattr(response_content.shopify_output, 'product_cache_key', None):
        cache_key = response_content.shopify_output.product_cache_key
    else:
        cache_key = None

    if not cache_key:
        return response_content

    logger.debug(f"Enriching response with cache key: {cache_key}")

    try:
        redis_client = get_redis()
        if not redis_client:
            logger.warning("Redis client not available for enrichment, using cached data as-is")
            return response_content

        # Retrieve full product data from Redis
        cached_data = redis_client.get(cache_key)
        if not cached_data:
            logger.warning(f"Cache key {cache_key} not found or expired")
            return response_content

        # Parse cached data
        product_data = json.loads(cached_data)

        # Convert ShopifyOutputDataLLM to ShopifyOutputData with ALL fields from Redis
        # LLM only provides cache_key + product_ids, everything else comes from Redis.
        # When the LLM omitted shopify_output, derive product_ids from the cached products.
        pageInfo = product_data.get("pageInfo", {})
        products = product_data.get("products", [])
        product_ids = llm_product_ids or [p.get("id") for p in products if p.get("id")]

        enriched_output = ShopifyOutputData(
            products=products,
            search_query=product_data.get("search_query"),
            search_type=product_data.get("search_type"),
            total_count=product_data.get("total_count"),
            has_more=pageInfo.get("hasNextPage", False),
            shop_domain=product_data.get("shop_domain"),
            product_cache_key=cache_key,
            product_ids=product_ids
        )

        # Replace LLM output with enriched output (type change: ShopifyOutputDataLLM → ShopifyOutputData)
        response_content.shopify_output = enriched_output
        logger.debug(f"Enriched response with {len(enriched_output.products)} products")

    except Exception as e:
        logger.error(f"Failed to enrich response from Redis: {str(e)}")
        traceback.print_exc()
        # Continue with non-enriched response

    return response_content


class ChatAgent(ChatAgentMCPMixin):
    def __init__(self, api_key: str, model_name: str = DEFAULT_CHATTERMATE_MODEL, model_type: str = "OPENAI", org_id: str = None, agent_id: str = None, customer_id: str = None, session_id: str = None, custom_system_prompt: str = None, transfer_to_human: bool | None = None, mcp_tools: list = None, source: str = None, channel: str = None, extra_context: str = None, base_url: str = None, choice_limits: Optional[InteractiveLimits] = None, host_action_functions: Optional[list] = None, turn_events: Optional[TurnEvents] = None):
        # NOTE: `source` is a knowledge-base document-name filter (see
        # KnowledgeSearchByAgent), NOT the messaging channel. `channel` is the
        # messaging channel tag ('web', 'telegram', ...) and must never be
        # passed as `source`.
        self.channel = channel or 'web'
        # Row id of the reply the last get_response stored (see get_response)
        self.last_bot_message_id = None
        # and the customer message it answered
        self.last_user_message_id = None
        # The handover card state stored on this turn's reply (handover_payload.py)
        self.last_handover = None
        # What this turn's tools did (reply_ui.py), and what the chat UI layer
        # drew from it for the reply
        self.turn_events = turn_events
        self.last_ui_extras = {}
        # Pictures and videos from the pages the answer was written from: what the
        # model may pick, and what it picked this turn (reply_ui.py)
        self.page_media = None
        self._turn_media = []
        # Channels that can show tappable choices get a reply schema that
        # offers them (ChannelChatResponse); everyone else's is unchanged.
        self._response_model = ChannelChatResponse if choice_limits is not None else ChatResponse
        # Initialize knowledge search tool if org_id and agent_id provided
        logger.debug(f"Initializing chat agent for agent_id: {agent_id} and org_id: {org_id} and source: {source}")
        tools = []
        knowledge_tool_prompt = ""  # Initialize to empty string
        self.knowledge_tool = None  # Holds the KnowledgeSearchByAgent for citation collection

        if org_id and agent_id:
            logger.debug(f"Initializing knowledge search tool for agent_id: {agent_id} and org_id: {org_id} and source: {source}")
            knowledge_tool = KnowledgeSearchByAgent(
                agent_id=agent_id, org_id=org_id, source=source)
            self.knowledge_tool = knowledge_tool
            tools.append(knowledge_tool)
            
            # Base knowledge tool prompt
            knowledge_tool_prompt = """
            You have access to the knowledge search tool. You can use this tool to search for information about the customer's query on product, services, policies, etc. Only use the tool if required, dont use it for general greeting. Dont hallucinate information. For all other queries other than general always search tools before answering.

            **IMPORTANT - Include URLs in Responses:**
            When tools return information that includes URLs, product links, documentation links, or reference URLs, you MUST include these URLs in your response to the customer. URLs provide valuable references and allow customers to access more detailed information. Always preserve and share URLs that are relevant to the customer's query."""
            # Said as an absolute, the rule above beat an operator's "never
            # share links" (it sits after the fenced operator block, unfenced)
            if settings.AGENT_LINKS_DEFER_TO_INSTRUCTIONS:
                knowledge_tool_prompt += LINKS_DEFER_TO_INSTRUCTIONS

            # Skipped on the `json`-tool path (Groq, local OpenAI-compatible
            # servers): those models already under-use the
            # search tool, and this line discourages it further.
            if not structured_output_via_tool(model_type):
                knowledge_tool_prompt += """

            IMPORTANT: If you attempt to search for information but cannot find relevant results after a few tries, or if you've already searched multiple times without success, respond with a helpful message like "I apologize, but I don't have specific information about that in our knowledge base at the moment. Is there anything else I can help you with?" Do not keep searching indefinitely."""
            

        # Get template instructions and Jira config in a single optimized query
        # Use context manager for database operations
        with SessionLocal() as db:
            jira_repo = JiraRepository(db)
            if agent_id:
                self.agent_data = jira_repo.get_agent_with_jira_config(agent_id)
            else:
                self.agent_data = None
            # Its own handover, nobody on it yet: it answers on meanwhile
            self.waiting_for_team = self._waits_for_team(db, session_id)
            
            # Check if Shopify is enabled for this agent while we have the db session
            shopify_config = None
            # "My orders" after an email check, and Add to cart on product cards, are a
            # Growth plan's (widget_plan.py), drawn by the chat UI layer (reply_ui.py)
            plan = widget_plan.features(db, org_id, (MY_ORDERS_FEATURE, SHOP_IN_CHAT_FEATURE)) if org_id else {}
            self.offers_my_orders = plan.get(MY_ORDERS_FEATURE, False)
            self.cards_add_to_cart = plan.get(SHOP_IN_CHAT_FEATURE, False) and self._shows_product_cards()
            if self.knowledge_tool is not None and self._can_show_page_media(custom_system_prompt):
                self.page_media = reply_ui.media_picker(db, org_id, agent_id)
            if agent_id and org_id and session_id:
                try:
                    shopify_config_repo = AgentShopifyConfigRepository(db)
                    shopify_config = shopify_config_repo.get_agent_shopify_config(agent_id)
                except Exception as e:
                    logger.error(f"Failed to get Shopify config: {e}")
                    shopify_config = None

            # Native AI ticketing takes precedence over the Jira toolkit when
            # the org's plan allows it AND this agent has ticketing switched on
            # (per-agent toggle, default on). Jira stays available for manual
            # escalation from the dashboard.
            self.ticketing_enabled = False
            if agent_id and org_id and session_id:
                try:
                    from app.services.ticket_access import ticketing_allowed
                    agent_toggle_on = getattr(self.agent_data, "ticketing_enabled", True) if self.agent_data else True
                    self.ticketing_enabled = agent_toggle_on and ticketing_allowed(db, org_id)
                except Exception as e:
                    logger.error(f"Failed to check ticketing access: {e}")

            # Load lead-capture config (prompt-driven, like transfer_to_human: a toggle;
            # the agent collects details conversationally and reports structured output).
            # Extract plain values while the session is open so they survive the block.
            # Known identity of an already-identified customer (authenticated
            # generate-token visitor, or one whose email/name we captured
            # earlier). Injected into the ticket instructions so the agent
            # doesn't ask an identified customer to repeat their email/name.
            self.known_customer_email = None
            self.known_customer_name = None
            self.known_customer_external_id = None
            if customer_id:
                try:
                    from app.repositories.customer import CustomerRepository
                    cust = CustomerRepository(db).get_by_id(customer_id)
                    if cust and trusts_identity_in_session(db, cust, session_id):
                        if not CustomerRepository.is_placeholder_email(cust.email):
                            self.known_customer_email = cust.email
                        self.known_customer_external_id = cust.external_id
                        if (cust.full_name or "").strip():
                            self.known_customer_name = cust.full_name.strip()
                except Exception as e:
                    logger.error(f"Failed to load customer identity: {e}")

            self.lead_capture_enabled = False
            self.lead_capture_fields = []
            self.lead_capture_require_consent = True
            self.lead_capture_guidance = None
            # Whether this visitor's lead was already captured on this agent. When true we
            # stop prompting for details (no nagging) and let the chat close normally.
            self.lead_already_captured = False
            if agent_id:
                try:
                    from app.repositories.lead_capture import LeadCaptureConfigRepository
                    lcc = LeadCaptureConfigRepository(db).get_by_agent(agent_id)
                    if lcc and plan_feature_on(db, org_id, LEAD_CAPTURE_FEATURE):
                        self.lead_capture_enabled = bool(lcc.enabled)
                        self.lead_capture_fields = lcc.fields or []
                        self.lead_capture_require_consent = bool(lcc.require_consent)
                        self.lead_capture_guidance = lcc.guidance
                        if self.lead_capture_enabled and customer_id:
                            from app.services.lead_capture import has_captured_lead
                            self.lead_already_captured = has_captured_lead(db, customer_id, agent_id)
                except Exception as e:
                    logger.error(f"Failed to load lead capture config: {e}")

            # Guardrail context: plain scalars captured while the session is
            # still open, so prompt assembly never touches the detached
            # `organization` relationship after this block closes.
            organization = getattr(self.agent_data, "organization", None) if self.agent_data else None
            agent_type = getattr(self.agent_data, "agent_type", None) if self.agent_data else None
            # Which surface guardrail events are attributed to, derived once.
            self._guardrail_surface = Surface.WIDGET if is_widget_channel(self.channel) else Surface.CHANNEL
            self._guardrail_ctx = GuardrailContext(
                org_name=getattr(organization, "name", None),
                domain=getattr(organization, "domain", None),
                agent_type=agent_type.value if hasattr(agent_type, "value") else agent_type,
                description=getattr(self.agent_data, "description", None) if self.agent_data else None,
                topic_scope=getattr(self.agent_data, "topic_scope", None) if self.agent_data else None,
                guardrail_prompt=getattr(self.agent_data, "guardrail_prompt", None) if self.agent_data else None,
                guardrail_enabled=getattr(self.agent_data, "guardrail_enabled", True) if self.agent_data else True,
                org_id=str(org_id) if org_id else None,
                agent_id=str(agent_id) if agent_id else None,
            )

            # Last in this session: a failed read here aborts its transaction,
            # and anything read after it would fail the whole reply
            self.taught_answers = self._load_taught_answers(db, agent_id)

        self.api_key = api_key
        self.model_name = model_name
        self.model_type = model_type
        self.base_url = base_url
        self.jira_instructions_added = False
        self.shopify_instructions_added = False
        self.mcp_instructions_added = False
        self.org_id = org_id
        self.agent_id = agent_id
        self.customer_id = customer_id
        self.session_id = session_id
        self.mcp_tools = mcp_tools or []
        
        # Determine transfer_to_human setting - use parameter if provided, otherwise use agent data
        if transfer_to_human is not None:
            self.transfer_to_human = transfer_to_human
        else:
            self.transfer_to_human = self.agent_data.transfer_to_human if self.agent_data else False

        # Initialize tools
        self.tools = []
        
        # Tools attach whether or not this agent can hand over: a handover is one
        # more way out of the conversation, and the prompt says which to use
        # (TOOLS_OR_PERSON_RULES).
        has_session = bool(self.agent_id and self.org_id and self.session_id)

        # Ticket tools: an agent's explicit Jira config wins (existing orgs
        # keep their Jira flow unchanged); native AI ticketing is the default
        # for everyone else. Never both — two create-ticket functions would
        # confuse the model.
        if has_session and self.agent_data and self.agent_data.jira_enabled:
            try:
                self.jira_tools = JiraTools(
                    agent_id=self.agent_id,
                    org_id=self.org_id,
                    session_id=self.session_id
                )
                self.tools.append(self.jira_tools)
            except Exception as e:
                logger.error(f"Failed to initialize Jira tools: {e}")
        elif has_session and self.ticketing_enabled:
            try:
                from app.tools.ticket_toolkit import TicketTools
                self.ticket_tools = TicketTools(
                    agent_id=self.agent_id,
                    org_id=self.org_id,
                    session_id=self.session_id
                )
                self.tools.append(self.ticket_tools)
            except Exception as e:
                logger.error(f"Failed to initialize ticket tools: {e}")
        
        # Add Shopify tools if agent has Shopify enabled
        if has_session and shopify_config and shopify_config.enabled:
            try:
                self.shopify_tools = ShopifyTools(
                    agent_id=self.agent_id,
                    org_id=self.org_id,
                    session_id=self.session_id
                )
                self.tools.append(self.shopify_tools)
            except Exception as e:
                logger.error(f"Failed to initialize Shopify tools: {e}")

        for toolkit in (getattr(self, 'ticket_tools', None), getattr(self, 'shopify_tools', None)):
            if toolkit is not None:
                toolkit.turn_events = self.turn_events
        if self.turn_events is not None and getattr(self, 'shopify_tools', None) is not None \
                and self.offers_my_orders:
            reply_ui.add_shopify_tools(self.shopify_tools)

        # Toolkits an installed extension adds for this agent (agent_extensions.py)
        self.extra_toolkits = agent_extensions.extra_toolkits(agent_extensions.ToolContext(
            agent_id=self.agent_id, org_id=self.org_id, session_id=self.session_id,
            channel=self.channel, turn_events=self.turn_events,
            cards_add_to_cart=bool(getattr(self, 'cards_add_to_cart', False)),
        )) if has_session else []
        for extra in self.extra_toolkits:
            self.tools.append(extra.toolkit)

        # Add MCP tools if provided
        if self.mcp_tools:
            self.tools.extend(self.mcp_tools)
            logger.debug(f"Added {len(self.mcp_tools)} MCP tools to agent")

        if self.agent_data:
            # Define end chat instructions to avoid long lines
            end_chat_with_rating = (
                "You should end the chat and request a rating ONLY when you are confident that: "
                "1) The customer's issue has been fully resolved and they have confirmed this, "
                "2) The customer explicitly requests to end the chat, "
                "3) There's a clear confirmation or acknowledgment from the customer that their needs have been met, "
                "4) The conversation has reached a natural conclusion after resolving the customer's query, or "
                "5) The requested task has been completed and confirmed by the customer. "
                "DO NOT end the chat just because the customer says \"thank you\" or \"thanks\" - "
                "this is often just politeness and not an indication that they want to end the conversation. "
                "Always check the conversation history to confirm the issue has been properly addressed before ending the chat."
            )
            
            end_chat_without_rating = (
                "You should end the chat ONLY when: "
                "1) The customer's issue has been fully resolved and they have confirmed this, "
                "2) The customer explicitly requests to end the chat, "
                "3) There's a clear confirmation or acknowledgment from the customer that their needs have been met, "
                "4) The conversation has reached a natural conclusion after resolving the customer's query, or "
                "5) The requested task has been completed and confirmed by the customer. "
                "DO NOT end the chat just because the customer says \"thank you\" or \"thanks\" - "
                "this is often just politeness and not an indication that they want to end the conversation. "
                "Always check the conversation history to confirm the issue has been properly addressed before ending the chat. Also generate a response in message field for end chat. e.g: Thank you for your time. Have a great day!"
            )
            
            # Build system message. Operator-authored text (workflow prompt or
            # dashboard instructions) is fenced so the platform policy block —
            # prepended at the end of assembly — can demote it below the
            # code-owned rules. Everything appended after this stays unfenced:
            # it is our own text and keeps full priority.
            system_message = ""
            if custom_system_prompt:
                # Use custom system prompt from workflow
                system_message = wrap_operator_block(custom_system_prompt)
            elif self.agent_data.instructions:
                system_message = wrap_operator_block("\n".join(self.agent_data.instructions)) + knowledge_tool_prompt
                if self.page_media is not None:
                    system_message += f"\n\n{self.page_media.instructions}"
                # Grounding rule: scopes the agent by what its knowledge base
                # can support rather than by a topic list. Sits beside
                # knowledge_tool_prompt, outside the operator fence, so a
                # tenant can neither edit nor delete it.
                # NOT applied to the custom_system_prompt (workflow) branch:
                # a workflow is explicitly composed, so its scope belongs in an
                # explicit guardrails node the builder adds, not injected here.
                system_message += guardrail_scope_prompt(self._guardrail_ctx)
            
            # Only an agent that can hand over offers the team. A workflow step
            # keeps the old wording: the workflow hands over, to its own team.
            honest_about_team = settings.AGENT_OFFER_TEAM_ONLY_IF_REACHABLE and not custom_system_prompt
            can_hand_over = self._can_reach_a_person() if honest_about_team else self.transfer_to_human
            can_open_ticket = self._can_open_ticket()
            # A workflow step keeps the old rule too
            answer_before_handover = settings.AGENT_ANSWER_BEFORE_HANDOVER and not custom_system_prompt

            # Add concise response instruction for better performance
            accuracy_rules = """
            
Keep your responses concise and focused. Provide clear, actionable information in 2-4 sentences unless a detailed explanation is specifically requested. Avoid unnecessary elaboration.

**CRITICAL: Tool Usage Guidelines:**
- If you need information from the user to complete a task, ASK them directly. DO NOT repeatedly call tools hoping to find the information.
- If a tool returns an error or indicates missing information, STOP calling tools and respond to the user.
- DO NOT call the same tool multiple times with the same parameters if it failed the first time.
- DO NOT call tools in a loop. If you've tried a few tools and haven't found what you need, ask the user for help.

**CRITICAL: Accuracy & Grounding (never invent facts):**
- NEVER make up or guess URLs, domain names, email addresses, phone numbers, prices, plan names, dates, or any other specific detail. Do not "complete" or "correct" a domain or link from memory.
- Only state a URL, contact detail, price, or fact if it appears in the knowledge base, tool results, or your configuration. Reproduce it exactly as written — do not alter the spelling, domain (e.g. .com vs .club), or path.
- If you don't have a specific detail from those sources, say you don't have it and offer to connect the visitor with the team, rather than providing a plausible-looking guess."""
            if self.waiting_for_team:
                accuracy_rules = accuracy_rules.replace(OFFER_THE_TEAM, TEAM_WILL_CONFIRM)
            elif honest_about_team and not can_hand_over:
                accuracy_rules = accuracy_rules.replace(
                    OFFER_THE_TEAM, offer_without_an_answer(can_open_ticket))
                # Tools that can arrange something with the team, like a booked call
                has_other_tools = bool(self.mcp_tools or self.extra_toolkits or host_action_functions)
                accuracy_rules += no_false_promises(
                    can_open_ticket, self.lead_capture_enabled, has_other_tools)
            system_message += accuracy_rules

            
            # Add transfer instructions if enabled
            if self.waiting_for_team:
                system_message += waiting_for_team_rule()
            elif can_hand_over:
                system_message += when_to_hand_over(answer_before_handover)
            elif honest_about_team:
                system_message += handover_off_rule(can_open_ticket, self._lead_pending())
            else:
                # Scoped to THIS conversation on purpose. Stated as a flat
                # "transfer is disabled", the model reads it as a fact about the
                # business and answers "we cannot hand chats to a human" — which
                # for an agent whose subject is its own product turns a setting
                # on one agent into a false claim about what the product does.
                system_message += """
                You cannot hand this conversation to a human agent — that is switched off for this chat.
                Do not offer it, and do not set transfer_to_human. This is a setting on you, not a fact
                about the business or its product: never tell the customer that the business has no human
                support or that the product cannot transfer chats. If they ask to speak to a person, say
                you cannot put them through from here, then help them yourself or open a ticket. If they
                ask what the product can do, answer from the knowledge base, not from this setting.
                """

            # Add lead-capture instructions (enabled = a toggle, like transfer_to_human).
            # The agent collects details conversationally and reports them as structured
            # output (lead_data / lead_summary / request_lead_capture). No form, no triggers.
            # Only prompt while the lead is still pending — once captured, don't nag.
            lead_pending = self._lead_pending()
            if lead_pending:
                # Split the configured fields into required vs optional; where each
                # one is reported is in app.agents.lead_fields.
                required_labels, optional_labels = [], []
                for f in self.lead_capture_fields:
                    label = describe_lead_field(f)
                    if label:
                        (required_labels if f.get('required') else optional_labels).append(label)
                # Email is always the minimum needed to record a lead.
                if not required_labels:
                    required_labels = ['email']
                ask_after_answer = settings.AGENT_LEAD_ASK_AFTER_ANSWER
                if ask_after_answer:
                    lc_prompt = LEAD_ASK_INTRO
                else:
                    lc_prompt = (
                        "\n\nLEAD CAPTURE (IMPORTANT): This is a lead-generation agent — collecting the visitor's "
                        "contact details is a primary goal. Help and deliver value first, then PROACTIVELY ask for "
                        "their details at a natural moment (a great time is right after you have answered their "
                        "question or given them something useful). Ask conversationally, one detail at a time — never "
                        "on the very first message, never mid-answer."
                    )
                lc_prompt += " Collect these details, asking naturally one at a time. REQUIRED: " + \
                    ", ".join(required_labels) + "."
                if optional_labels:
                    lc_prompt += (
                        " ALSO TRY TO COLLECT (optional — they enrich the lead; genuinely ask for each one, but "
                        "do not insist if the visitor skips or declines): " + ", ".join(optional_labels) + "."
                        + (LEAD_ASK_OPTIONAL_TIMING if ask_after_answer else
                           " Ask for these optional details EARLY, while collecting — do not skip straight to "
                           "recording after only getting the email.")
                        + " Ask for each optional field AT MOST ONCE."
                    )
                lc_prompt += (
                    " As you learn each standard detail, set the matching response field: email in lead_email, "
                    "name in lead_name, company in lead_company, phone in lead_phone. Only fill a field with what "
                    "the visitor ACTUALLY told you — never guess or infer a value (e.g. do not use the company as "
                    "the name); leave a field empty if they did not give it."
                    + (LEAD_EXTRA_INSTRUCTION if has_custom_fields(self.lead_capture_fields) else "") +
                    " EMAIL VALIDATION: a valid email must contain an '@' and a domain with a dot (e.g. "
                    "jane@acme.com). If what the visitor gives is NOT a valid email (e.g. 'arun.com', a bare "
                    "domain, or just a name), do NOT accept it, do NOT set lead_email, and do NOT claim you "
                    "recorded it — politely point out it looks incomplete and ask again for a full email address."
                )
                # The visitor may already be known - they passed the email gate, or the
                # embedding app identified them with a token. Without this the agent asks
                # them to type an address we are already storing and then tells them
                # "Email: Not provided", which is the same "we have this already" wart
                # the ticket instructions below avoid.
                known_lead_bits = []
                if self.known_customer_email:
                    known_lead_bits.append(
                        f'their email is "{self.known_customer_email}" - put exactly that in lead_email'
                    )
                if self.known_customer_name:
                    known_lead_bits.append(
                        f'their name is "{self.known_customer_name}" - put exactly that in lead_name'
                    )
                if known_lead_bits:
                    lc_prompt += (
                        " ALREADY KNOWN: " + "; ".join(known_lead_bits) + "."
                        " Do NOT ask for these and do NOT ask the visitor to confirm or repeat them - you"
                        " already have them, so count them as collected when deciding whether you can record"
                        " the lead. If the visitor volunteers a different value, use theirs instead."
                    )

                # The record trigger is: a valid email + every REQUIRED field + consent.
                # Required fields (beyond email) genuinely gate recording; optional ones
                # never do. Build the trigger text from the required fields so marking a
                # field "required" in the UI actually makes the agent insist on it.
                extra_required = [l for l in required_labels if l.strip().lower() != 'email']
                trigger = "a valid email (in lead_email)"
                if extra_required:
                    trigger += " AND the required details (" + ", ".join(extra_required) + ")"
                if self.lead_capture_require_consent:
                    lc_prompt += (
                        " ORDER: ask for the email and the other details first, and ask for consent LAST. "
                        " CONSENT REQUIRED: before recording you MUST get the visitor's explicit agreement to be "
                        "contacted (a clear yes). If the visitor clearly agrees to be contacted (e.g. 'yes', 'yes "
                        "you can contact me', 'sure, go ahead'), treat that as consent immediately — set "
                        "lead_consent=true and do NOT ask for consent again."
                    )
                    trigger += " AND consent"
                lc_prompt += (
                    " RECORD NOW — the MOMENT you have " + trigger + ", you MUST in that SAME response "
                    "(1) make sure lead_email holds the exact email the visitor gave, (2) set request_lead_capture "
                    "to true, (3) set lead_consent to true, and (4) write a short lead_summary qualifying this "
                    "lead. Do this even if OPTIONAL fields are still missing — NEVER keep asking for an optional "
                    "field once you have " + trigger + ", and never ask for the same field twice. Required fields "
                    "above DO gate recording: keep asking for a required field until you have it (or the visitor "
                    "clearly refuses). CRITICAL: request_lead_capture=true is INVALID unless lead_email is set. "
                    "Confirm back what you captured (e.g. 'Great — I'll have someone reach out at jane@acme.com'). "
                    "Make ONE genuine attempt overall; if they decline to share details, respect it and keep helping."
                )
                if self.lead_capture_guidance:
                    lc_prompt += " Additional guidance from the business: " + self.lead_capture_guidance
                system_message += lc_prompt

            # Add end chat instructions. While a lead-capture attempt is still pending, the
            # normal "end on natural conclusion / thank you" rules would let the model bail
            # before ever asking, so replace them with a gated version that forces the ask
            # first. Once the lead is captured (or capture is off), use the normal rules.
            if lead_pending:
                system_message += (LEAD_END_CHAT_BY_INSTRUCTIONS if settings.AGENT_LEAD_DEFERS_TO_INSTRUCTIONS
                                   else LEAD_END_CHAT)
            elif self.agent_data.ask_for_rating:
                system_message += f"\n{end_chat_with_rating}"
            else:
                system_message += f"\n{end_chat_without_rating}"
            
            # Where a handover can't happen, a ticket stays the way to reach the team
            can_reach_a_person = self._can_reach_a_person()
            team_is_reached = can_reach_a_person or self.waiting_for_team

            # Add native ticketing instructions when AI ticketing drives the
            # ticket tools (explicit agent Jira config takes precedence below)
            if self.ticketing_enabled and not (self.agent_data and self.agent_data.jira_enabled):
                # For an already-identified customer, hand the agent their known
                # email/name so it passes them straight to create_ticket instead
                # of asking the customer to repeat details we already have.
                if self.known_customer_email or self.known_customer_name or self.known_customer_external_id:
                    known_bits = []
                    if self.known_customer_name:
                        known_bits.append(f'name "{self.known_customer_name}"')
                    if self.known_customer_email:
                        known_bits.append(f'account email "{self.known_customer_email}"')
                    if self.known_customer_external_id:
                        known_bits.append(f'account ID "{self.known_customer_external_id}" (not an email: the '
                                          'ticket already has it)')
                    identity_instruction = (
                        "This customer is already identified — " + ", ".join(known_bits) + ". "
                        "Pass these directly as customer_name and customer_email when calling "
                        "create_ticket. Do NOT ask the customer to provide or confirm their "
                        "email or name again."
                    )
                else:
                    identity_instruction = (
                        "BEFORE creating a ticket, collect the customer's identity so the support "
                        "AI can look them up in the connected systems: their account email, and "
                        "their registered name. If they've already given the email or name in this "
                        "conversation, use those values. If not, ask for them in one short message "
                        "and wait for the reply before calling create_ticket. Then pass them as "
                        "customer_email and customer_name. Never invent an email or name; if the "
                        "customer declines, create the ticket without them."
                    )
                when_to_ticket = ticket_criteria(
                    team_is_reached,
                    "The issue is a technical problem you cannot resolve from the knowledge base",
                    "The user explicitly asks for a ticket or escalation",
                )
                ticket_instructions = f"""
                You have access to native support-ticket tools:
                1. check_existing_ticket — check if this conversation already has a ticket, and which unresolved tickets the customer has from earlier conversations (always call this first)
                2. create_ticket — open a support ticket that the team's AI investigator and humans will work on
                3. get_ticket_status — look up a ticket's current status

                {when_to_ticket}

                If check_existing_ticket lists open_tickets, decide first whether the customer is reporting one of those issues again. The same issue (even worded differently, or with an update): don't ask for their email or name. Call create_ticket with same_issue_as set to that ticket's number, then tell the customer you added this to their existing ticket, with its number. A different issue: create a ticket for it with same_issue_as "new".

                {identity_instruction}

                After creating a ticket, tell the customer their ticket number and that the team is investigating.
                Priorities are: urgent, high, medium, low.
                """
                system_message += "\n\n" + ticket_instructions
                self.jira_instructions_added = True
            # Add Jira instructions if Jira is enabled (and native ticketing is not)
            elif self.agent_data and self.agent_data.jira_enabled:
                when_to_ticket = ticket_criteria(
                    team_is_reached,
                    "The issue is complex and requires human intervention",
                    "The user explicitly requests to create a ticket",
                )
                jira_instructions = f"""
                You have access to Jira integration tools. You can use these tools to:
                1. Create a Jira ticket for issues that need further attention
                2. Check if a ticket already exists for the current conversation
                3. Get the status of an existing ticket

                To create a ticket, you can either:
                - Use the create_jira_ticket function directly
                - Include the following fields in your response:
                - create_ticket: Set to true to create a ticket
                - ticket_summary: A brief summary of the issue (required if create_ticket is true)
                - ticket_description: A detailed description of the issue (required if create_ticket is true)
                - ticket_priority: The priority level of the ticket (optional, defaults to "Medium")

                {when_to_ticket}
                """
                system_message += "\n\n" + jira_instructions
                self.jira_instructions_added = True
            
            # Add Shopify instructions if Shopify is enabled
            if shopify_config and shopify_config.enabled:
                # Simplified Shopify Instructions for faster LLM processing
                shopify_instructions = """
                You have access to Shopify tools for products and orders. Use `limit` of 8 for product searches.

                **CRITICAL RESPONSE RULES:**
                - Your message must ONLY contain simple conversational text (under 50 words)
                - NEVER include product details, prices, images, or URLs in your message
                - Examples: "Here are some options for you.", "I found several products.", "Your order has been shipped."

                **Product Search Filters:**
                Both `search_products` and `recommend_products` support these optional filters:
                - `min_price`: Minimum price (e.g., 100.00 for products >= $100)
                - `max_price`: Maximum price (e.g., 500.00 for products <= $500)
                - `vendor`: Brand/vendor name (e.g., 'Nike', 'Burton')

                Examples:
                - "snowboard under $600" → use `max_price=600`
                - "shoes between $50 and $200" → use `min_price=50, max_price=200`
                - "Nike products" → use `vendor='Nike'`

                **Product Tools Response:**
                When Shopify tools return products, you MUST include ONLY these 2 fields in your `shopify_output`:
                - `product_cache_key`: Copy this from the tool response (REQUIRED)
                - `product_ids`: Copy this array from the tool response (REQUIRED)

                DO NOT include any other fields (shop_domain, total_count, products, etc.) - backend will populate everything from cache

                **Cart:** you cannot add anything to a customer's cart. Never say you did. Customers add products themselves, from CART_PLACES.

                **Order Tools:**
                - Before looking up an order, ask for BOTH the order number and the email address used at checkout. Order details are only shared when both match
                - Only use an email the customer typed in this chat; never guess one. An email from your own instructions or their account details does not count: ask them to type it
                - You can look up one order at a time and cannot list a customer's orders. If they ask for all their orders, ask for the order number they mean
                - Use customer-friendly language: "Your order has been shipped" not "FULFILLED"
                - Make tracking numbers clickable links
                """
                cart_places = "the product card or the store" if self.cards_add_to_cart else "the store"
                system_message += "\n\n" + shopify_instructions.replace("CART_PLACES", cart_places)
                self.shopify_instructions_added = True

            # What an extension's toolkits are for (agent_extensions.py)
            for extra in getattr(self, 'extra_toolkits', []):
                if extra.instructions:
                    cart_places = "the product card or the store" if self.cards_add_to_cart else "the store"
                    system_message += "\n\n" + extra.instructions.replace("CART_PLACES", cart_places)
                if extra.products:
                    # Product replies need the longer answer budget the Shopify tools get
                    self.shopify_instructions_added = True

            # Add MCP tools instructions if MCP tools are available
            if self.mcp_tools:
                mcp_instructions = """
                You have access to MCP (Model Context Protocol) tools that provide additional capabilities.
                These tools allow you to interact with external systems and perform various operations.
                Use these tools when they can help answer the customer's questions or solve their problems.
                Always use the appropriate tool for the specific task at hand.
                """
                system_message += "\n\n" + mcp_instructions
                self.mcp_instructions_added = True

            # Settles the overlap between the lists above, so it comes after them
            if can_reach_a_person and (self.tools or host_action_functions):
                changes_orders = any(extra.changes_orders for extra in getattr(self, 'extra_toolkits', []))
                system_message += "\n\n" + tools_or_person_rules(changes_orders, answer_before_handover)
        else:
            system_message = [
                "You are a helpful customer service agent.",
            ]

        # What the business taught this agent. After every other rule it wins over,
        # workflow steps included, and before what changes with each conversation.
        taught = taught_answers_prompt(self.taught_answers)
        if taught:
            if isinstance(system_message, list):
                system_message = [*system_message, taught]
            else:
                system_message += "\n\n" + taught

        # Per-conversation context (e.g. the outbound template that opened this
        # thread). Appended last so it composes with the configured behaviour —
        # custom_system_prompt REPLACES the prompt, which is exactly what this
        # must never do. Same additive pattern as the Jira/Shopify sections.
        if extra_context:
            if isinstance(system_message, list):
                system_message = [*system_message, extra_context]
            else:
                system_message += "\n\n" + extra_context

        # Tappable choices, only where the channel can show them — every other
        # surface keeps an unchanged prompt.
        if choice_limits is not None:
            instructions = choice_instructions(choice_limits)
            if isinstance(system_message, list):
                system_message = [*system_message, instructions]
            else:
                system_message += "\n\n" + instructions

        # Platform guardrail policy — single choke point covering all three
        # branches above (workflow custom prompt, agent instructions, and the
        # no-agent default). Prepends the code-owned policy, appends the
        # precedence anchor, and always returns a str (which also fixes the
        # legacy list form crashing the Groq append below).
        system_message = apply_guardrail_policy(system_message, self._guardrail_ctx)

        # Initialize model with utility function
        base_max_tokens = 2000 if (self.shopify_instructions_added or self.mcp_instructions_added) else 1000
        # Groq's GPT-OSS spends output tokens reasoning BEFORE the `json` tool call;
        # too small a budget truncates the tool arguments into invalid JSON. The
        # catalog sets that floor per provider; an opted-in self-hosted server gets
        # none, as its context window may not fit one.
        base_max_tokens = max(base_max_tokens, min_output_tokens(model_type))
        def make_model():
            return create_model(
                model_type=model_type,
                api_key=api_key,
                model_name=model_name,
                max_tokens=base_max_tokens,
                base_url=base_url,
            )
        model = make_model()
        # The json-tool re-ask runs on its own model instance (agno sets
        # tools and response format on the model it runs).
        self._make_model = make_model

        # Use shared database engine to avoid connection leaks
        # Previously this created a new engine per ChatAgent instance, exhausting connections
        storage = EncryptedPostgresAgentStorage(table_name="agent_sessions", db_engine=engine)
        
       
        # Combine all tools
        all_tools = tools.copy()
        if hasattr(self, 'tools') and self.tools:
           all_tools.extend(self.tools)
        # Actions the host page runs for the visitor; calling one pauses the run
        # until the page answers (see app.agents.host_actions).
        if host_action_functions:
            all_tools.extend(host_action_functions)

        # Some providers can't combine response_format (JSON mode) with tools: Groq
        # rejects it, llama.cpp fails to build the grammar, LM Studio stops calling
        # tools. For those (structured_output_via_tool: Groq, plus any provider in
        # JSON_TOOL_OUTPUT_PROVIDERS, e.g. OPENAI_COMPATIBLE for a local server) we
        # register a `json` tool and read the ChatResponse from its arguments;
        # other providers keep agno's native response_model path.
        # See build_groq_response_tool above.
        self._json_tool_capture = {}
        self._use_json_tool_output = structured_output_via_tool(model_type)
        if self._use_json_tool_output:
            all_tools.append(build_groq_response_tool(self._json_tool_capture, choice_limits is not None))
            system_message = (system_message or "") + _GROQ_JSON_INSTRUCTION
            if self.knowledge_tool is not None:
                system_message += _SEARCH_FIRST_INSTRUCTION
                if taught:
                    system_message += SEARCH_NOT_NEEDED
            response_model = None
            structured_outputs = False
        else:
            response_model = self._response_model
            structured_outputs = True

        self._base_instructions = system_message or ""
        self.agent = Agent(
           name=self.agent_data.name if self.agent_data else "Default Agent",
           session_id=session_id,
           model=model,
           tools=all_tools,
           instructions=system_message,
           agent_id=str(agent_id),
           storage=storage,
           memory=BoundedHistoryMemory(),
           add_history_to_messages=True,
           tool_call_limit=settings.AGENT_TOOL_CALL_LIMIT,
           num_history_responses=5,  # Reduced from 10 to 5 to minimize context size and improve speed
           read_chat_history=True,
           markdown=False,
           debug_mode=settings.ENVIRONMENT == "development",
           user_id=str(customer_id),
           session_state={"status": "active"},
           response_model=response_model,
           structured_outputs=structured_outputs,
           system_message_role="system",
           user_message_role="user",
           show_tool_calls=settings.ENVIRONMENT == "development"
          )

    async def _recover_without_json_tool(self, response) -> ChatResponse:
        """json-tool path: the model ended with plain text. Keep that text as the
        reply, and ask once more for the turn's structured fields so its actions
        (a handover above all) aren't lost. See app.agents.json_tool_repair."""
        recovered = recover_groq_no_capture(response)
        draft = _salvage_groq_answer_text(response)
        if is_field_residue(recovered.message, _GROQ_JSON_TOOL_SCHEMA):
            # The model began writing the tool call as text ("transfer_to_human:")
            logger.warning("json-tool path: the reply was only field names; not shown")
            recovered.message = _EMPTY_TURN_FALLBACK
        visitor_message = last_visitor_message(response)
        if not draft or not visitor_message:
            return recovered
        # The text already held the structured reply (JSON written as text)
        if recovered.transfer_to_human or recovered.end_chat or isinstance(_lenient_json_load(draft), dict):
            return recovered
        can_transfer = self._can_reach_a_person()
        # A pending lead capture must ask for details before the chat ends
        can_end_chat = not self._lead_pending()
        timeout = self._reask_budget()
        # Nothing it could record, or no time left in the turn for it
        if not (can_transfer or can_end_chat) or timeout < _REASK_MIN_SECONDS:
            return recovered
        fields = await ask_for_json_tool(
            self._make_model,
            _GROQ_JSON_TOOL_SCHEMA,
            visitor_message,
            draft,
            can_transfer=can_transfer,
            can_end_chat=can_end_chat,
            timeout=timeout,
        )
        if not fields:
            return recovered
        logger.info(f"json-tool re-ask recovered the turn's actions: {sorted(k for k, v in fields.items() if v)}")
        return _build_chat_response_from_capture({**fields, "message": recovered.message}, self._response_model)

    @staticmethod
    def _load_taught_answers(db, agent_id) -> list:
        """The agent's switched-on taught answers. A reply without them beats no reply."""
        if not agent_id:
            return []
        try:
            return TaughtAnswerRepository(db).enabled_pairs(agent_id)
        except Exception as e:
            logger.error(f"Failed to load taught answers: {e}")
            return []

    def _given_number_note(self, session_id: str) -> str:
        """Reminds the agent of a phone number this visitor already typed."""
        try:
            with SessionLocal() as db:
                return given_number_note(
                    ChatRepository(db).get_customer_messages(session_id, latest=GIVEN_MESSAGES_READ))
        except Exception as e:
            # Worth one repeated question, not a failed reply
            logger.error(f"Could not read what the visitor already gave: {error_outline(e)}")
            return ""

    def _lead_pending(self) -> bool:
        """Lead capture is on and this visitor's lead isn't recorded yet. Someone
        the business signed in by its own id is a customer, never a lead."""
        return bool(getattr(self, 'lead_capture_enabled', False)
                    and not getattr(self, 'lead_already_captured', False)
                    and not getattr(self, 'known_customer_external_id', None))

    @staticmethod
    def _waits_for_team(db, session_id) -> bool:
        session = SessionToAgentRepository(db).get_session(session_id) if session_id else None
        return session is not None and ai_answers_while_waiting(session)

    def _can_reach_a_person(self) -> bool:
        """Whether this turn may hand over. Needs no team: without one the chat goes
        to everyone who can answer it (services/handover_team.py)."""
        return bool(self.agent_data and self.transfer_to_human and not getattr(self, 'waiting_for_team', False))

    def _can_open_ticket(self) -> bool:
        return bool(self.ticketing_enabled or (self.agent_data and self.agent_data.jira_enabled))

    def _reask_budget(self) -> float:
        """Seconds the re-ask may take: what is left of the turn's
        AGENT_RUN_TIMEOUT, capped, so a slow turn isn't made much slower."""
        started = getattr(self, '_turn_started', None)
        left = settings.AGENT_RUN_TIMEOUT - (time.monotonic() - started if started else 0)
        return max(0.0, min(left, _REASK_TIMEOUT_SECONDS))

    def _reset_turn(self) -> None:
        """Before a context-overflow retry: what the failed attempt searched must be
        searchable again, and its cards are not this turn's."""
        if getattr(self, "knowledge_tool", None) is not None:
            self.knowledge_tool.reset_turn()
        if getattr(self, "turn_events", None) is not None:
            self.turn_events.reset()

    async def _arun(self, message: str, session_id: str):
        """One agent run under AGENT_RUN_TIMEOUT, with the context-overflow
        retry. The retry is a fresh turn, so what the failed attempt searched
        must be searchable again."""
        self._turn_started = time.monotonic()
        if settings.AGENT_LEAD_KNOWS_GIVEN_NUMBER and self._lead_pending():
            self.agent.instructions = self._base_instructions + self._given_number_note(session_id)
        return await run_with_overflow_recovery(
            self.agent,
            message,
            session_id,
            timeout=settings.AGENT_RUN_TIMEOUT,
            before_retry=self._reset_turn,
        )

    async def _get_llm_response_only(self, message: str, session_id: str = None, org_id: str = None, agent_id: str = None, customer_id: str = None) -> ChatResponse:
        """
        Get LLM response without storing messages in chat history.
        Used by workflow execution to avoid duplicate message storage.
        """
        try:
            # Update session and IDs if provided
            if session_id:
                self.session_id = session_id
            if org_id:
                self.org_id = org_id
            if agent_id:
                self.agent_id = agent_id
            if customer_id:
                self.customer_id = customer_id
                
            self.agent.session_id = session_id

            # Guardrail: COUNT-ONLY on the workflow path. This method persists
            # nothing and the workflow layer owns control flow, so a block here
            # would silently break node routing — signals are recorded and the
            # policy block in the prompt does the refusing.
            check_inbound(
                message,
                ctx=self._guardrail_ctx,
                surface=Surface.WORKFLOW,
                session_id=session_id,
                allow_block=False,
            )

            # Get AI response WITHOUT storing user message
            self._json_tool_capture.clear()
            if self.knowledge_tool is not None:
                self.knowledge_tool.reset_turn()
            try:
                response = await self._arun(message, session_id)
            except asyncio.TimeoutError:
                logger.warning(
                    f"Agent run timed out after {settings.AGENT_RUN_TIMEOUT}s and was cancelled "
                    f"(session_id={session_id}, agent_id={agent_id}, org_id={org_id})"
                )
                raise
            except Exception as arun_exc:
                # json-tool path only: Groq rejects a truncated `json` tool call as invalid JSON;
                # salvage the (mostly-complete) fields so the lead/end_chat survive.
                # Other providers re-raise unchanged — no behavior change for them.
                salvaged = _salvage_groq_json_error(arun_exc) if self._use_json_tool_output else None
                # Empty salvage means nothing usable survived — re-raise so the normal
                # error reply is shown instead of a bare "No response generated".
                if not salvaged:
                    raise
                logger.warning("json tool call unparseable (likely truncated); salvaged structured fields")
                response_content = _build_chat_response_from_capture(salvaged, self._response_model)
            else:
                # The json-tool path returns the structured turn via the `json` tool; everything
                # else parses agno's native structured output.
                if self._use_json_tool_output and self._json_tool_capture:
                    response_content = _build_chat_response_from_capture(self._json_tool_capture, self._response_model)
                elif self._use_json_tool_output:
                    # The model finished without the `json` tool — recover its answer text.
                    response_content = await self._recover_without_json_tool(response)
                else:
                    response_content = parse_response_content(response, self._response_model)

            place_lead_question(response_content, self._lead_pending())
            response_content = ensure_nonempty_message(response_content)
            logger.debug(f"Response content: {response_content}")

            # Output guardrail: replace a reply that leaked policy text,
            # count the model's own scope refusals.
            response_content.message, _ = check_output(
                response_content.message,
                ctx=self._guardrail_ctx,
                surface=Surface.WORKFLOW,
                session_id=session_id,
            )

            # Enrich Shopify response with full product data from Redis
            response_content = enrich_shopify_response(response_content, session_id, fallback_cache_key=self._shopify_fallback_cache_key())

            self._products_for_surface(response_content)

            # Don't handle end chat or transfer here - let workflow handle it
            # Don't store any messages - let workflow handle storage

            return response_content

        except Exception as e:
            logger.error(f"Chat agent error: {provider_error(e)}\n{error_trace(e)}")
            error_message = GENERIC_ERROR_MESSAGE
            
            # Create error response without storing
            error_response = ChatResponse(
                message=error_message,
                transfer_to_human=False,
                transfer_reason=None,
                transfer_description=None,
                end_chat=False,
                end_chat_reason=None,
                end_chat_description=None,
                request_rating=False,
                create_ticket=False,
                shopify_output=None
            )
            
            return error_response

    async def _handle_end_chat(self, response_content: ChatResponse, session_id: str, db, force_rating: bool | None = None) -> ChatResponse:
        """
        Handle end chat logic including session updates and rating requests.
        
        Args:
            response_content: The chat response content
            session_id: The session ID
            db: Database session
            force_rating: Optional parameter to override agent's ask_for_rating setting.
                         If None, uses agent's default setting.
                         If True, forces rating request.
                         If False, disables rating request.
            
        Returns:
            Updated ChatResponse object
        """
        session_repo = SessionToAgentRepository(db)
        
        # Determine if rating should be requested
        if not is_widget_channel(self.channel):
            # Rating is a widget-only feature: external channels have no
            # rating UI, so asking there leaves the customer a dead-end prompt.
            # Shopify counts as the widget — see WIDGET_CHANNELS.
            should_request_rating = False
        elif force_rating is not None:
            # Use the forced setting from workflow configuration
            should_request_rating = force_rating
        else:
            # Use agent's default setting
            should_request_rating = self.agent_data and self.agent_data.ask_for_rating
            
        response_content.request_rating = should_request_rating

        session_repo.update_session(
            session_id,
            {
                "status": SessionStatus.CLOSED,
                "end_chat_reason": response_content.end_chat_reason.value if response_content.end_chat_reason else None,
                "end_chat_description": response_content.end_chat_description,
                # closed_at: stamped (timezone-aware) by the model on the status change
            }
        )

        # Add rating request to the message if enabled
        if should_request_rating:
            rating_message = "\n\nThank you for chatting with us! Would you please take a moment to rate your experience? Your feedback helps us improve our service."
            response_content.message += rating_message
            
        return response_content

    async def _handle_transfer(self, response_content: ChatResponse, session_id: str, org_id: str, agent_id: str, customer_id: str, db, chat_repo: ChatRepository, transfer_group_id: str = None, handover_message: Optional[str] = None, from_workflow: bool = False) -> ChatResponse:
        """
        Handle transfer to human logic including session updates, notifications, and availability checks.
        
        Args:
            response_content: The chat response content (can be None for workflow transfers)
            session_id: The session ID
            org_id: Organization ID
            agent_id: Agent ID
            customer_id: Customer ID
            db: Database session
            chat_repo: Chat repository instance
            transfer_group_id: Optional specific group ID to transfer to (for workflow transfers)
            handover_message: A workflow handover node's own line, sent instead of a model-written one
            from_workflow: A workflow step handed over, with or without a team of its own
            
        Returns:
            Updated ChatResponse object
        """
        from app.models.schemas.chat import TransferReasonType

        if transfer_group_id and not GroupRepository(db).org_has_group(transfer_group_id, org_id):
            # The node's team was deleted (or is not this org's): hand over to the
            # agent's default team, as a node with no team does
            logger.warning(f"Transfer group {transfer_group_id} not found for org {org_id}; "
                           "using the agent's default group")
            transfer_group_id = None

        # Determine transfer source and group
        if transfer_group_id:
            logger.debug(f"Transfer group ID: {transfer_group_id}")
            # Workflow transfer - use provided group ID and transfer details from LLM response
            team_ids = [transfer_group_id]
            # Use transfer reason/description from LLM response if available, otherwise fallback
            if response_content and response_content.transfer_reason:
                transfer_reason = response_content.transfer_reason.value
                transfer_description = response_content.transfer_description or "Transfer requested by workflow"
            else:
                transfer_reason = TransferReasonType.KNOWLEDGE_GAP.value
                transfer_description = "Transfer requested by workflow"
            notification_message = "A chat has been transferred to your group via workflow."
        else:
            team_ids = [group.id for group in getattr(self.agent_data, 'groups', None) or []]
            transfer_reason = response_content.transfer_reason.value if response_content.transfer_reason else None
            transfer_description = response_content.transfer_description
            notification_message = f"A chat has been transferred to your group. Reason: {transfer_reason or 'Not specified'}"

        # The first team with someone in it, or no group: then the chat waits for
        # everyone who can answer it
        teams = staffed_groups(db, team_ids)
        group_id = teams[0].id if teams else None
        if group_id is None:
            notification_message = f"{WAITING_CHAT_TITLE}. Reason: {transfer_reason or 'Not specified'}"
        
        # Get chat history
        chat_history = await chat_repo.get_session_history(session_id)
        
        # Update session with transfer details
        session_repo = SessionToAgentRepository(db)
        session_repo.update_session(
            session_id, 
            {
                "status": "TRANSFERRED",
                "transfer_reason": transfer_reason,
                "transfer_description": transfer_description,
                "group_id": group_id,
                # A workflow's handover is the end of its flow, not a wait to fill
                "ai_answers_while_waiting": not from_workflow,
            }
        )

        await notify_chat_event(
            db=db,
            user_ids=[user.id for user in handover_people(db, org_id, [group_id] if group_id else [])],
            event=ChatNotificationEvent.CHAT_TRANSFER,
            title="New Chat Transfer",
            message=notification_message,
            metadata={
                "session_id": session_id,
                "transfer_reason": transfer_reason,
                "transfer_description": transfer_description
            }
        )

        # Get availability-based response
        availability_response = await get_agent_availability_response(
            agent=self.agent_data,
            customer_id=customer_id,
            chat_history=chat_history,
            db=db,
            api_key=self.api_key,
            model_name=self.model_name,
            model_type=self.model_type,
            base_url=self.base_url,
            session_id=session_id,
            transfer_group_id=transfer_group_id,
            fixed_message=handover_message
        )
        
        # Create ChatResponse object
        updated_response = ChatResponse(
            message=availability_response["message"],
            transfer_to_human=availability_response["transfer_to_human"],
            transfer_reason=availability_response.get("transfer_reason"),
            transfer_description=availability_response.get("transfer_description"),
            end_chat=False,
            end_chat_reason=None,
            end_chat_description=None,
            request_rating=False,
            create_ticket=False,
            shopify_output=None
        )

        self.store_handover_reply(
            updated_response, session_id, org_id, agent_id, customer_id, chat_repo,
            workflow_transfer=from_workflow, transfer_group_id=transfer_group_id)
        return updated_response

    def store_handover_reply(self, updated_response: ChatResponse, session_id: str, org_id: str, agent_id: str,
                             customer_id: str, chat_repo: ChatRepository, workflow_transfer: bool = False,
                             transfer_group_id: Optional[str] = None) -> None:
        """Store a handover's reply with its card, and ask the widget for the
        visitor's contact details. A workflow handover records its group (None
        when the agent has no team to route to)."""
        # Signal the widget to collect the visitor's contact details (handoff happened,
        # whether or not a live agent was available).
        updated_response.request_contact = True
        # This line replaces the answer the media was picked for
        self._turn_media = []

        # Prepare message attributes
        attributes = {
            "transfer_to_human": updated_response.transfer_to_human,
            "transfer_reason": updated_response.transfer_reason.value if updated_response.transfer_reason else None,
            "transfer_description": updated_response.transfer_description,
            "end_chat": updated_response.end_chat,
            "end_chat_reason": updated_response.end_chat_reason.value if updated_response.end_chat_reason else None,
            "end_chat_description": updated_response.end_chat_description,
            "request_rating": updated_response.request_rating,
            "shopify_output": updated_response.shopify_output
        }
        
        attributes.update(self._widget_extras(updated_response))
        attributes.update(getattr(self, '_turn_reply_attributes', None) or {})

        # Add workflow-specific attributes
        if workflow_transfer:
            attributes["workflow_transfer"] = True
            attributes["transfer_group_id"] = transfer_group_id
        
        # Store transfer response
        self._store_bot_message(chat_repo, {
            "message": updated_response.message,
            "message_type": "bot",
            "session_id": session_id,
            "organization_id": org_id,
            "agent_id": agent_id,
            "customer_id": customer_id,
            "attributes": attributes
        })

    def _shopify_fallback_cache_key(self):
        """Redis key for products a Shopify tool fetched during THIS turn, else None.

        Used to attach products when the model omits shopify_output. Gated on the
        toolkit having actually cached this turn so a previous turn's still-live
        cache can never be pinned onto an unrelated reply.
        """
        tools = getattr(self, 'shopify_tools', None)
        if tools and getattr(tools, 'has_cached_products', False):
            return tools.product_cache_key
        return agent_extensions.cached_products_key(getattr(self, 'extra_toolkits', []))

    async def handle_workflow_transfer(self, session_id: str, org_id: str, agent_id: str, customer_id: str, transfer_group_id: str, db, chat_repo: ChatRepository, llm_response: ChatResponse = None, handover_message: Optional[str] = None) -> ChatResponse:
        """
        Handle transfer to human from workflow with specific group ID.
        This is a convenience wrapper around _handle_transfer for workflow transfers.
        
        Args:
            session_id: The session ID
            org_id: Organization ID
            agent_id: Agent ID
            customer_id: Customer ID
            transfer_group_id: The specific group ID to transfer to
            db: Database session
            chat_repo: Chat repository instance
            llm_response: The LLM response containing transfer reason and description
            handover_message: The handover node's own line; None has the model word it
            
        Returns:
            ChatResponse object with transfer response
        """
        return await self._handle_transfer(
            response_content=llm_response,  # Pass the LLM response to get transfer reason/description
            session_id=session_id,
            org_id=org_id,
            agent_id=agent_id,
            customer_id=customer_id,
            db=db,
            chat_repo=chat_repo,
            transfer_group_id=transfer_group_id,
            handover_message=handover_message,
            from_workflow=True
        )

    def _shows_product_cards(self) -> bool:
        """The widget with a chat UI layer draws a reply's products as cards;
        everywhere else they are written out in the reply (reply_ui.py)."""
        return is_widget_channel(self.channel) and reply_ui.installed()

    def _can_show_page_media(self, custom_system_prompt: Optional[str]) -> bool:
        """The widget panel draws them and a messaging channel sends them. A
        workflow's prompt is the builder's own, and its replies are text."""
        return not custom_system_prompt and (self.turn_events is not None or not is_widget_channel(self.channel))

    def _products_for_surface(self, response_content: ChatResponse) -> None:
        """A reply's products as this surface shows them: cards carry the links, so
        the text loses its URLs; without cards the products are listed in the text."""
        products = getattr(response_content.shopify_output, 'products', None)
        if not products:
            return
        response_content.message = remove_urls_from_message(response_content.message)
        if not self._shows_product_cards():
            response_content.message = with_product_list(response_content.message, response_content.shopify_output)

    def _widget_extras(self, response_content: ChatResponse) -> dict:
        """What the redesigned widget restores from history: follow-up
        choices, the handover card and what the chat UI layer drew for this
        turn (reply_ui.py)."""
        extras = {}
        choices = widget_choices(response_content) if is_widget_channel(self.channel) else []
        if choices:
            extras["quick_replies"] = choices
        self.last_handover = handover_payload(response_content)
        if self.last_handover:
            extras["handover"] = self.last_handover
        # Only the layer's own keys (reply_ui.payload_keys): never the reply's
        self.last_ui_extras = reply_ui.reply_extras(self.turn_events)
        if self._turn_media:
            self.last_ui_extras[reply_ui.MEDIA_KEY] = self._turn_media
        extras.update(self.last_ui_extras)
        return extras

    def _store_bot_message(self, chat_repo: ChatRepository, message_data: dict) -> None:
        """Persist a reply and remember its row (see get_response). A ChatAgent
        serves a single turn, so the last one stored is this turn's reply."""
        self.last_bot_message_id = chat_repo.create_message(message_data).id

    async def get_response(self, message: str, session_id: str = None, org_id: str = None, agent_id: str = None, customer_id: str = None, user_attributes: dict = None,
                           message_for_model: Optional[str] = None) -> ChatResponse:
        """
        Get a response from the agent.

        `user_attributes` are stored on the customer's message row (e.g. the
        button a channel customer tapped). `message_for_model` is what the model
        reads when it needs more than the words stored and shown. The stored reply's row id is left
        on `last_bot_message_id` so a caller can annotate that exact row, and the
        customer's on `last_user_message_id`.
        """
        self.last_bot_message_id = None
        self.last_user_message_id = None
        self.last_handover = None
        self.last_ui_extras = {}
        try:
            # Update session and IDs if provided
            if session_id:
                self.session_id = session_id
            if org_id:
                self.org_id = org_id
            if agent_id:
                self.agent_id = agent_id
            if customer_id:
                self.customer_id = customer_id
                
            # Pre-LLM guardrail: strong injection signals are counted, and (in
            # blocking modes) stop the turn before inference. Checked before
            # the insert so the verdict rides on the user row's attributes.
            guardrail_verdict = check_inbound(
                message,
                ctx=self._guardrail_ctx,
                surface=self._guardrail_surface,
                session_id=session_id,
            )

            # Use context manager for database operations
            with SessionLocal() as db:
                chat_repo = ChatRepository(db)

                self.agent.session_id = session_id

                # Create user message
                self.last_user_message_id = chat_repo.create_message({
                    "message": message,
                    "message_type": "user",
                    "session_id": session_id,
                    "organization_id": org_id,
                    "agent_id": agent_id,
                    "customer_id": customer_id,
                    "attributes": {**(user_attributes or {}), **guardrail_verdict.as_attributes()}
                }).id

                if guardrail_verdict.block:
                    # Blocked pre-inference: reply with the canned line, store
                    # it like any bot turn, and never call the model.
                    blocked_response = ChatResponse(
                        message=guardrail_verdict.reply,
                        transfer_to_human=False,
                        transfer_reason=None,
                        transfer_description=None,
                        end_chat=False,
                        end_chat_reason=None,
                        end_chat_description=None,
                        request_rating=False,
                        create_ticket=False,
                        shopify_output=None
                    )
                    self._store_bot_message(chat_repo, {
                        "message": guardrail_verdict.reply,
                        "message_type": "bot",
                        "session_id": session_id,
                        "organization_id": org_id,
                        "agent_id": agent_id,
                        "customer_id": customer_id,
                        "attributes": {**guardrail_verdict.as_attributes(), "source": MessageSource.SYSTEM.value}
                    })
                    return blocked_response

                # Get AI response; storing the message left a read open,
                # which mustn't hold the connection through the model call
                release_connection(db)
                return await self._run_turn(message_for_model or message, session_id, org_id, agent_id, customer_id, db, chat_repo)

        except Exception as e:
            return self._error_turn(e, session_id, org_id, agent_id, customer_id)

    async def answer_app_event(self, message: str, session_id: str, org_id: str, agent_id: str,
                               customer_id: str, reply_attributes: Optional[dict] = None):
        """A turn the embedding page asked for (services/host_events.py). `message`
        carries the app's event, fenced as data, for the model only: nothing is
        stored as the user's. The reply is stored with `reply_attributes`."""
        self.last_bot_message_id = None
        self.last_handover = None
        self.last_ui_extras = {}
        self.session_id, self.org_id, self.agent_id, self.customer_id = session_id, org_id, agent_id, customer_id
        try:
            with SessionLocal() as db:
                chat_repo = ChatRepository(db)
                self.agent.session_id = session_id
                release_connection(db)
                return await self._run_turn(message, session_id, org_id, agent_id, customer_id, db, chat_repo,
                                            reply_attributes=reply_attributes)
        except Exception as e:
            return self._error_turn(e, session_id, org_id, agent_id, customer_id)

    async def _run_turn(self, message: str, session_id: str, org_id: str, agent_id: str, customer_id: str,
                        db, chat_repo: ChatRepository, reply_attributes: Optional[dict] = None):
        """Run the model on `message` and finish the reply, or return the pause
        when it called host actions."""
        # Reset citation collection and shown chunks for this turn
        if self.knowledge_tool is not None:
            self.knowledge_tool.page_media = self.page_media
            self.knowledge_tool.reset_turn()
        self._json_tool_capture.clear()
        _salvaged_content = None
        try:
            response = await self._arun(message, session_id)
        except asyncio.TimeoutError:
            logger.warning(
                f"Agent run timed out after {settings.AGENT_RUN_TIMEOUT}s and was cancelled "
                f"(session_id={session_id}, agent_id={agent_id}, org_id={org_id})"
            )
            raise
        except Exception as arun_exc:
            # json-tool path only: salvage a truncated `json` tool call (see get_response).
            salvaged = _salvage_groq_json_error(arun_exc) if self._use_json_tool_output else None
            # Empty salvage → nothing usable; re-raise for the normal error reply.
            if not salvaged:
                raise
            logger.warning("json tool call unparseable (likely truncated); salvaged structured fields")
            _salvaged_content = _build_chat_response_from_capture(salvaged, self._response_model)
            response = None

        # The model called host actions: nothing is stored or sent until
        # the page answers and continue_response finishes the reply.
        paused = paused_turn(response)
        if paused is not None:
            return paused

        return await self._finish_turn(response, _salvaged_content, session_id, org_id,
                                       agent_id, customer_id, db, chat_repo, reply_attributes)

    async def _finish_turn(self, response, _salvaged_content, session_id: str, org_id: str, agent_id: str,
                           customer_id: str, db, chat_repo: ChatRepository,
                           reply_attributes: Optional[dict] = None) -> ChatResponse:
        """Turn a finished agno run into the reply: parse it, attach citations,
        apply the output guardrail, handle end-chat and transfer, store it."""
        # Stored on the reply row, a handover's too (answer_app_event)
        self._turn_reply_attributes = dict(reply_attributes or {})
        # The json-tool path returns the structured turn via the `json` tool; everything
        # else parses agno's native structured output.
        if _salvaged_content is not None:
            response_content = _salvaged_content
        elif self._use_json_tool_output and self._json_tool_capture:
            response_content = _build_chat_response_from_capture(self._json_tool_capture, self._response_model)
        elif self._use_json_tool_output:
            # The model finished without the `json` tool — recover its answer text.
            response_content = await self._recover_without_json_tool(response)
        else:
            response_content = parse_response_content(response, self._response_model)

        # The model's picks leave the text before anything else reads it
        response_content.message, self._turn_media = reply_ui.take_media(self.page_media, response_content.message)

        # Attach knowledge-base citations gathered during this turn (overrides any
        # value the LLM may have produced — this field is system-managed).
        if self.knowledge_tool is not None and self.knowledge_tool.collected_sources:
            from app.models.schemas.chat import SourceRef
            response_content.sources = [
                SourceRef(**s) for s in self.knowledge_tool.collected_sources
            ]
        else:
            response_content.sources = None

        # request_contact is system-managed (set only by the transfer handler);
        # clear anything the LLM may have produced.
        response_content.request_contact = False

        # The lead ask joins the reply only on a turn that helped (lead_ask.py)
        place_lead_question(response_content, self._lead_pending())

        # What the model itself wrote — before an empty-turn fallback or
        # the guardrail can replace it (see drop_stale_choices)
        model_message = response_content.message
        response_content = ensure_nonempty_message(response_content)
        logger.debug(f"Response content: {response_content}")

        # Output guardrail: replace a reply that leaked policy text,
        # count the model's own scope refusals.
        response_content.message, _ = check_output(
            response_content.message,
            ctx=self._guardrail_ctx,
            surface=self._guardrail_surface,
            session_id=session_id,
        )
        drop_stale_choices(response_content, model_message)
        if response_content.message != model_message:
            # Picked for the answer that was replaced
            self._turn_media = []

        # Enrich Shopify response with full product data from Redis
        response_content = enrich_shopify_response(response_content, session_id, fallback_cache_key=self._shopify_fallback_cache_key())

        self._products_for_surface(response_content)

        # The team still has this chat to answer: the AI doesn't close it
        if getattr(self, 'waiting_for_team', False):
            response_content.end_chat = False
            response_content.request_rating = False

        # Handle end chat and rating request
        if response_content.end_chat:
            response_content = await self._handle_end_chat(response_content, session_id, db)

        # Handle transfer 
        if response_content.transfer_to_human and self._can_reach_a_person():
            response_content = await self._handle_transfer(
                response_content=response_content,
                session_id=session_id,
                org_id=org_id,
                agent_id=agent_id,
                customer_id=customer_id,
                db=db,
                chat_repo=chat_repo,
                transfer_group_id=None  # Use agent's default group for regular transfers
            )
            return response_content

        # Reaching here means no live transfer happened — either transfer is
        # disabled for this agent, the model didn't actually request one, or the
        # chat is already with the team. Clear any stray transfer flag the model
        # may have set so the widget does not prompt the visitor for contact
        # details or tell them it will connect them to a teammate.
        if response_content.transfer_to_human:
            logger.debug(
                "Clearing model-set transfer_to_human flag (no transfer performed)")
            response_content.transfer_to_human = False
            response_content.transfer_reason = None
            response_content.transfer_description = None
            # A handover may come with no words of its own
            if not response_content.message and getattr(self, 'waiting_for_team', False):
                response_content.message = in_customer_language(db, session_id, QUEUED_FOR_HUMAN_NOTICE)

        # Store AI response with all attributes
        attributes = {
            "transfer_to_human": response_content.transfer_to_human,
            "transfer_reason": response_content.transfer_reason.value if response_content.transfer_reason else None,
            "transfer_description": response_content.transfer_description,
            "end_chat": response_content.end_chat,
            "end_chat_reason": response_content.end_chat_reason.value if response_content.end_chat_reason else None,
            "end_chat_description": response_content.end_chat_description,
            "request_rating": response_content.request_rating,
            "shopify_output": response_content.shopify_output
        }

        # Persist citations so reloaded history can render them too
        if response_content.sources:
            attributes["sources"] = [s.model_dump() for s in response_content.sources]
        attributes.update(self._widget_extras(response_content))
        attributes.update(self._turn_reply_attributes)

        # Add ticket attributes if present
        if response_content.create_ticket:
            attributes.update({
                "create_ticket": response_content.create_ticket,
                "ticket_summary": response_content.ticket_summary,
                "ticket_description": response_content.ticket_description,
                "integration_type": response_content.integration_type,
                "ticket_id": response_content.ticket_id,
                "ticket_status": response_content.ticket_status,
                "ticket_priority": response_content.ticket_priority
            })
        
        
        self._store_bot_message(chat_repo, {
            "message": response_content.message,
            "message_type": "bot",
            "session_id": session_id,
            "organization_id": org_id,
            "agent_id": agent_id,
            "customer_id": customer_id,
            "attributes": attributes
        })
        return response_content

    async def continue_response(self, run_id: str, results: dict, session_id: str = None, org_id: str = None,
                                agent_id: str = None, customer_id: str = None):
        """Resume a reply that paused on host actions, now that each call has an
        outcome (`results`: tool-call id -> text for the model). May pause again."""
        self.last_bot_message_id = None
        try:
            with SessionLocal() as db:
                chat_repo = ChatRepository(db)
                self.agent.session_id = session_id
                if self.knowledge_tool is not None:
                    self.knowledge_tool.page_media = self.page_media
                    self.knowledge_tool.reset_turn()
                release_connection(db)
                self._json_tool_capture.clear()
                tools = paused_run_tools(self.agent, run_id, session_id)
                if tools is None:
                    raise RuntimeError(f"No paused run {run_id} in session {session_id}")
                response = await asyncio.wait_for(
                    self.agent.acontinue_run(
                        run_id=run_id,
                        updated_tools=fill_results(tools, results),
                        session_id=session_id,
                        stream=False,
                    ),
                    timeout=settings.AGENT_RUN_TIMEOUT,
                )
                paused = paused_turn(response)
                if paused is not None:
                    return paused
                return await self._finish_turn(response, None, session_id, org_id, agent_id, customer_id, db, chat_repo)
        except Exception as e:
            return self._error_turn(e, session_id, org_id, agent_id, customer_id)

    def _error_turn(self, e: Exception, session_id: str, org_id: str, agent_id: str, customer_id: str) -> ChatResponse:
        """The reply when a turn fails: logged, stored and returned."""
        logger.error(f"Chat agent error: {provider_error(e)}\n{error_trace(e)}")
        error_message = GENERIC_ERROR_MESSAGE
        
        # Create error response
        error_response = ChatResponse(
            message=error_message,
            transfer_to_human=False,
            transfer_reason=None,
            transfer_description=None,
            end_chat=False,
            end_chat_reason=None,
            end_chat_description=None,
            request_rating=False,
            create_ticket=False,
            shopify_output=None
        )
        
        # Store error message
        try:
            with SessionLocal() as db:
                chat_repo = ChatRepository(db)
                self._store_bot_message(chat_repo, {
                    "message": error_message,
                    "message_type": "bot",
                    "session_id": session_id,
                    "organization_id": org_id,
                    "agent_id": agent_id,
                    "customer_id": customer_id,
                    "attributes": {"error": str(e), "source": MessageSource.SYSTEM.value}
                })
        except Exception as store_error:
            logger.error(f"Failed to store error message: {str(store_error)}")
        
        return error_response

    @staticmethod
    async def test_api_key(api_key: str, model_type: str, model_name: str, base_url: str = None) -> bool:
        """Test if the API key is valid for the given model type.

        Args:
            api_key: The API key to test
            model_type: The type of model (OPENAI, ANTHROPIC, etc.)
            model_name: The name of the model
            base_url: Custom API endpoint, used by OPENAI_COMPATIBLE

        Returns:
            bool: True if the API key is valid

        Raises:
            ValueError: If the model type is not supported
        """
        try:
            from app.utils.agno_utils import test_model_api_key
            return await test_model_api_key(api_key, model_type, model_name, base_url=base_url)
        except Exception as e:
            traceback.print_exc()
            logger.error(f"Error testing API key: {str(e)}")
            return False
