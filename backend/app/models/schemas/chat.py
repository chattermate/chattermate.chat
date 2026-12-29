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

from pydantic import BaseModel, Field, field_validator, model_validator
from typing import List, Optional, Dict, Any
from uuid import UUID
from datetime import datetime
from enum import Enum
from app.models.session_to_agent import SessionStatus
from app.channels.constants import MAX_CHOICE_LENGTH, MAX_CHOICE_OPTIONS
from app.models.chat_history import CLIENT_ID_MAX_LENGTH
from app.models.schemas.shown_email import ShownEmail
from app.services.file_upload_service import MAX_FILE_SIZE


class CustomerNameUpdate(BaseModel):
    """A teammate naming the customer from the inbox."""
    full_name: str = Field(..., max_length=255)

    @field_validator('full_name')
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Name cannot be empty')
        return value


class CustomerInfo(BaseModel):
    id: UUID
    email: ShownEmail
    full_name: Optional[str]
    # Integrator-supplied fields (e.g. student_name, center_name) set via
    # POST /generate-token's `custom_data`, shown to agents in the chat inbox.
    meta_data: Optional[Dict[str, Any]] = None
    phone: Optional[str] = None
    # Their id in the business's own system
    external_id: Optional[str] = None


class AgentInfo(BaseModel):
    # None for a deleted agent's chats (see repositories/chat._agent_info)
    id: Optional[UUID] = None
    name: str
    display_name: Optional[str]
    # False means this agent never answers with AI, so an unclaimed chat of its
    # is waiting for a person rather than being handled.
    ai_replies_enabled: bool = True

class TransferReasonType(str, Enum):
    UNABLE_TO_ANSWER = "UNABLE_TO_ANSWER"
    NEED_MORE_INFO = "NEED_MORE_INFO"
    KNOWLEDGE_GAP = "KNOWLEDGE_GAP"
    NEED_TO_CALL = "NEED_TO_CALL"
    NEED_TO_EMAIL = "NEED_TO_EMAIL"
    NEED_TO_MEET = "NEED_TO_MEET"
    FRUSTRATED = "FRUSTRATED"
    REPEAT_INSTRUCTIONS = "REPEAT_INSTRUCTIONS"
    DIRECT_REQUEST = "DIRECT_REQUEST"
    HIGH_PRIORITY_ISSUE = "HIGH_PRIORITY_ISSUE"
    COMPLIANCE_ISSUE = "COMPLIANCE_ISSUE"

class EndChatReasonType(str, Enum):
    ISSUE_RESOLVED = "ISSUE_RESOLVED"
    CUSTOMER_REQUEST = "CUSTOMER_REQUEST"
    CONFIRMATION_RECEIVED = "CONFIRMATION_RECEIVED"
    FAREWELL = "FAREWELL"
    THANK_YOU = "THANK_YOU"
    NATURAL_CONCLUSION = "NATURAL_CONCLUSION"
    TASK_COMPLETED = "TASK_COMPLETED"

# Define a model for a single Shopify product image
class ShopifyProductImage(BaseModel):
    src: Optional[str] = Field(default=None)
    alt: Optional[str] = Field(default=None)

    class Config:
        json_encoders = {
            UUID: str  # Convert UUID to string
        }
        from_attributes = True

# Define a model for a single Shopify product
class ShopifyProduct(BaseModel):
    id: Optional[str] = Field(default=None)
    title: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    handle: Optional[str] = Field(default=None)
    product_type: Optional[str] = Field(default=None)
    vendor: Optional[str] = Field(default=None)
    total_inventory: Optional[int] = Field(default=None)
    price: Optional[str] = Field(default=None)
    price_max: Optional[str] = Field(default=None)
    currency: Optional[str] = Field(default=None)
    image: Optional[ShopifyProductImage] = Field(default=None)
    tags: Optional[List[str]] = Field(default_factory=list)
    created_at: Optional[str] = Field(default=None)
    updated_at: Optional[str] = Field(default=None)
    price_formatted: Optional[str] = Field(default=None)
    variant_title: Optional[str] = Field(default=None)
    # Set only when one click can add this product (see cart_variant_id)
    cart_variant_id: Optional[str] = Field(default=None)
    # The widget's carousel and product sheet (shopify_toolkit.product_from_node)
    published: Optional[bool] = Field(default=None)
    tracks_inventory: Optional[bool] = Field(default=None)
    has_choices: Optional[bool] = Field(default=None)
    # The store sells it but none can be bought right now (shopify_toolkit.is_sold_out)
    sold_out: Optional[bool] = Field(default=None)
    # The product's own page, for a store whose links aren't /products/<handle>
    url: Optional[str] = Field(default=None)

    class Config:
        json_encoders = {
            UUID: str  # Convert UUID to string
        }
        from_attributes = True

# LLM Response Model - ONLY cache key and product IDs (ultra-minimal)
class ShopifyOutputDataLLM(BaseModel):
    """Shopify output model for LLM responses - ONLY cache key and product IDs to minimize tokens"""
    product_cache_key: str = Field(description="Redis cache key - REQUIRED when Shopify tools return products")
    product_ids: List[str] = Field(description="List of product IDs - REQUIRED when Shopify tools return products")

    class Config:
        json_encoders = {
            UUID: str
        }
        from_attributes = True

# Socket/Frontend Response Model - WITH products field (what frontend receives)
class ShopifyOutputData(BaseModel):
    """Shopify output model for socket/frontend responses - includes full product data"""
    products: Optional[List[ShopifyProduct]] = Field(default_factory=list)
    search_query: Optional[str] = Field(default=None)
    search_type: Optional[str] = Field(default=None)
    total_count: Optional[int] = Field(default=None)
    has_more: Optional[bool] = Field(default=None)
    shop_domain: Optional[str] = Field(default=None, description="Shopify shop domain for constructing product URLs")
    product_cache_key: Optional[str] = Field(default=None, description="Redis cache key for backend reference")
    product_ids: Optional[List[str]] = Field(default=None, description="List of product IDs for backend reference")

    class Config:
        json_encoders = {
            UUID: str  # Convert UUID to string
        }
        from_attributes = True

    def dict(self, *args, **kwargs):
        # Override dict method to ensure proper serialization
        d = super().dict(*args, **kwargs)
        # Convert any remaining non-serializable objects to strings
        return d

    def json(self, *args, **kwargs):
        # Override json method to ensure proper serialization
        return self.dict()

class ChatClose(BaseModel):
    """Closing a conversation from the inbox."""
    # Asked only where the widget can show it
    request_rating: bool = True


# A bound, not a style rule: well past what any channel takes in one message
AGENT_REPLY_MAX_LENGTH = 20_000
# The widget and the inbox both attach up to three
MAX_FILES_PER_MESSAGE = 3
# base64 of the largest file FileUploadService takes (4 characters per 3 bytes)
REPLY_FILE_MAX_CHARS = -(-MAX_FILE_SIZE // 3) * 4


class ReplyFile(BaseModel):
    """A file sent with a reply: base64 content with its name and type, or the
    id of one uploaded beforehand. FileUploadService checks the rest."""
    upload_id: Optional[int] = Field(default=None, ge=1)
    content: Optional[str] = Field(default=None, min_length=1, max_length=REPLY_FILE_MAX_CHARS)
    filename: Optional[str] = Field(default=None, min_length=1, max_length=255)
    content_type: Optional[str] = Field(default=None, min_length=1, max_length=255)
    size: int = Field(default=0, ge=0)

    @model_validator(mode='after')
    def _names_a_file(self) -> 'ReplyFile':
        if self.upload_id is None and not (self.content and self.filename and self.content_type):
            raise ValueError('A file needs an upload_id, or its content, filename and content_type')
        return self


class AgentReplyCreate(BaseModel):
    """A reply from the inbox."""
    message: str = Field(default='', max_length=AGENT_REPLY_MAX_LENGTH)
    # The inbox's own id for it: sending it again stores nothing twice
    client_id: Optional[str] = Field(default=None, min_length=1, max_length=CLIENT_ID_MAX_LENGTH)
    files: List[ReplyFile] = Field(default_factory=list, max_length=MAX_FILES_PER_MESSAGE)


class MessageEdit(BaseModel):
    """A sent reply's new text."""
    message: str = Field(min_length=1, max_length=4000)

    @field_validator('message')
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('A reply needs some text')
        return value


class Message(BaseModel):
    id: Optional[int] = None
    message: Optional[str] = None
    message_type: str
    created_at: datetime
    attributes: Optional[dict] = None
    # Channel messages: the platform's id and its latest delivery receipt
    external_message_id: Optional[str] = None
    channel_status: Optional[str] = None
    shopify_output: Optional[ShopifyOutputData] = None
    end_chat: Optional[bool] = None
    end_chat_reason: Optional[EndChatReasonType] = None
    end_chat_description: Optional[str] = None
    agent_name: Optional[str] = None
    # Who on the team wrote it (agent messages): the inbox labels yours "You"
    user_id: Optional[UUID] = None
    user_name: Optional[str] = None
    attachments: Optional[list] = None  # List of file attachments with signed URLs
    # A reply the inbox sent: its own id for it (agent_reply.py)
    client_id: Optional[str] = None
    
    @model_validator(mode='before')
    @classmethod
    def validate_end_chat_reason(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate end_chat_reason field to ensure it's a valid enum value or None."""
        if isinstance(data, dict) and 'end_chat_reason' in data and data['end_chat_reason'] is not None:
            valid_reasons = [reason.value for reason in EndChatReasonType]
            if data['end_chat_reason'] not in valid_reasons:
                # If invalid value, set to None
                data['end_chat_reason'] = None
        return data

    class Config:
        from_attributes = True
        json_encoders = {
            UUID: str,
            datetime: lambda v: v.isoformat()
        }


class AgentReplyResult(BaseModel):
    """The reply as stored, and whether it reached the customer."""
    message: Message
    # Stored but not delivered: why, and the fix
    delivery_error: Optional[str] = None
    # A WhatsApp template would reopen the conversation
    can_template: bool = False


class ChatOverviewResponse(BaseModel):
    customer: CustomerInfo
    agent: AgentInfo
    last_message: Optional[str] = None
    updated_at: datetime
    message_count: int
    status: SessionStatus
    channel: str = 'web'
    group_id: Optional[UUID]
    # The human agent handling the chat, if one has taken it over. None means
    # the AI still has it — the inbox needs this to label the row.
    user_id: Optional[UUID] = None
    user_name: Optional[str] = None
    # When it last moved to the team's queue: the inbox's waiting time
    handed_over_at: Optional[datetime] = None
    # A short AI-written title, once the chat has closed
    title: Optional[str] = None
    sentiment_label: Optional[str] = None
    snoozed_until: Optional[datetime] = None
    # The AI stays quiet until then: the team is answering outside ChatterMate
    ai_paused_until: Optional[datetime] = None
    # Brought in from elsewhere then (a phone's old chats)
    imported_at: Optional[datetime] = None
    session_id: UUID


class InboxCountsResponse(BaseModel):
    """Each inbox view's size in the caller's scope (see inbox_views): the
    navigation badges and the inbox's view list."""
    open: int
    waiting_for_human: int
    assigned_to_me: int
    ai_handling: int = 0
    negative: int = 0
    resolved_by_ai_today: int = 0
    mentions: int = 0
    snoozed: int = 0
    # Open conversations per channel ('web', 'whatsapp', ...)
    channels: Dict[str, int] = {}


class NoteMention(BaseModel):
    user_id: UUID
    name: Optional[str] = None


class ConversationNoteResponse(BaseModel):
    """A note the team left on a conversation; the customer never sees it."""
    id: int
    body: str
    user_id: Optional[UUID] = None
    user_name: Optional[str] = None
    # A note the AI agent wrote about something it did
    agent_id: Optional[UUID] = None
    agent_name: Optional[str] = None
    mentions: List[NoteMention] = []
    created_at: datetime


class NoteCreate(BaseModel):
    """A note for the team, and the teammates it @-mentions."""
    body: str = Field(min_length=1, max_length=4000)
    mentions: List[UUID] = Field(default_factory=list, max_length=20)


class FileKindInfo(BaseModel):
    """A kind of file a chat takes beyond the usual ones (services/file_kinds.py)."""
    category: str
    # Extension, with its dot -> MIME type
    types: Dict[str, str]
    max_bytes: int


class ChatDetailResponse(BaseModel):
    customer: CustomerInfo
    agent: AgentInfo
    messages: List[Message]
    status: SessionStatus
    channel: str = 'web'
    # Which connected channel account this conversation arrived on; None for web.
    channel_account_id: Optional[UUID] = None
    group_id: Optional[UUID]
    session_id: UUID
    user_id: Optional[UUID]
    user_name: Optional[str]
    # The handover: when, why, and the AI's summary for whoever picks it up
    handed_over_at: Optional[datetime] = None
    transfer_reason: Optional[str] = None
    transfer_description: Optional[str] = None
    sentiment_label: Optional[str] = None
    title: Optional[str] = None
    snoozed_until: Optional[datetime] = None
    # The AI stays quiet until then: the team is answering outside ChatterMate
    ai_paused_until: Optional[datetime] = None
    # Brought in from elsewhere then (a phone's old chats)
    imported_at: Optional[datetime] = None
    # Minutes a person's sent reply stays editable on this channel; None: the
    # channel can't change a sent message
    message_edit_minutes: Optional[int] = None
    file_kinds: List[FileKindInfo] = []
    # The team's notes, kept apart from `messages` (what the customer saw)
    notes: List[ConversationNoteResponse] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
        json_encoders = {
            UUID: str,
            datetime: lambda v: v.isoformat()
        }

class SourceRef(BaseModel):
    """A knowledge-base source used to ground an answer (for citation chips).
    `url`, `title` and `description` come from the page's stored metadata when
    it has them (crawled pages), for the widget's link chips and link card."""
    name: str
    type: str
    url: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None


class LeadExtraField(BaseModel):
    """One lead detail the agent's settings ask for beyond email, name, company and phone."""
    key: str = Field(description="The detail's key, exactly as your instructions give it.")
    value: str = Field(description="What the visitor said for it.")


class ChatResponse(BaseModel):
    message: str = Field(description="The response from the agent. IMPORTANT: When shopify_output is present, DO NOT include product images, URLs, prices, or product details in this field - all product info should ONLY go in the shopify_output field. Keep the message conversational.")
    transfer_to_human: bool = Field(description="Whether to transfer the conversation to a human")
    end_chat: bool = Field(description="Whether to end the chat and request rating")
    transfer_reason: Optional[TransferReasonType] = Field(default=None, description="Transfer reason Type should be one of the following: UNABLE_TO_ANSWER, NEED_MORE_INFO, KNOWLEDGE_GAP, NEED_TO_CALL, NEED_TO_EMAIL, NEED_TO_MEET, FRUSTRATED, REPEAT_INSTRUCTIONS, DIRECT_REQUEST, HIGH_PRIORITY_ISSUE, COMPLIANCE_ISSUE")
    transfer_description: Optional[str] = Field(default=None, description="Detailed description for the transfer")
    end_chat_reason: Optional[EndChatReasonType] = Field(default=None, description="End chat reason Type should be one of the following: ISSUE_RESOLVED, CUSTOMER_REQUEST, CONFIRMATION_RECEIVED, FAREWELL, THANK_YOU, NATURAL_CONCLUSION, TASK_COMPLETED")
    end_chat_description: Optional[str] = Field(default=None, description="Detailed description for ending the chat")
    request_rating: bool = Field(description="Whether to request a rating from the customer")

    # Ticket creation fields
    create_ticket: bool = Field(description="Whether to create a ticket in the integrated system (Jira, Zendesk, etc.)")
    ticket_summary: Optional[str] = Field(default=None, description="Summary/title for the ticket to be created")
    ticket_description: Optional[str] = Field(default=None, description="Detailed description for the ticket to be created")
    integration_type: Optional[str] = Field(default=None, description="Type of integration to use for ticket creation")
    ticket_id: Optional[str] = Field(default=None, description="ID of the created ticket (filled after creation)")
    ticket_status: Optional[str] = Field(default=None, description="Status of the created ticket (filled after creation)")
    ticket_priority: Optional[str] = Field(default=None, description="Priority level for the ticket (e.g., 'High', 'Medium', 'Low')")

    # Shopify Output Field - Uses LLM model (no products field)
    shopify_output: Optional[ShopifyOutputDataLLM] = Field(default=None, description="Shopify product cache info. ONLY include: product_cache_key, product_ids, shop_domain, total_count. DO NOT include products array.")

    # Knowledge-base citations (system-managed). The LLM must NOT populate this; it is
    # filled automatically from the knowledge search tool after the response is generated.
    sources: Optional[List[SourceRef]] = Field(default=None, description="System-managed knowledge citations. Do not populate — set automatically.")

    # System-managed: set when a handoff/ticket happens so the widget shows the contact form
    # (even when no agents are available and transfer_to_human ends up False).
    request_contact: Optional[bool] = Field(default=False, description="System-managed. Do not populate — set automatically on handoff.")

    # LLM-set (only when lead capture is enabled): the agent collects details
    # conversationally and reports them here, mirroring how transfer_to_human works.
    request_lead_capture: bool = Field(default=False, description="Set to true ONLY when you have collected the visitor's contact details (at least a valid email in lead_email) and — if consent is required — they have explicitly agreed to be contacted. This records the lead.")
    # Explicit scalar fields for the standard contact details. These are used INSTEAD of a
    # free-form dict because OpenAI strict structured outputs cannot emit an open-ended
    # object (additionalProperties) — a Dict field always comes back empty. Named scalar
    # fields populate reliably. The widget records the lead from these.
    lead_email: Optional[str] = Field(default=None, description="The visitor's email address exactly as they gave it, e.g. 'jane@acme.com'. Fill this as soon as they share it.")
    lead_name: Optional[str] = Field(default=None, description="The visitor's name, if they share it.")
    lead_company: Optional[str] = Field(default=None, description="The visitor's company/organization, if they share it.")
    lead_phone: Optional[str] = Field(default=None, description="The visitor's phone number, if they share it.")
    lead_data: Optional[Dict[str, Any]] = Field(default=None, description="System-managed. Do not populate — use lead_email/lead_name/lead_company/lead_phone instead.")
    lead_extra: Optional[List[LeadExtraField]] = Field(default=None, description="Leave empty unless your instructions list other details to collect. One item per such detail the visitor gave: its key and their answer.")
    lead_summary: Optional[str] = Field(default=None, description="A 1-2 sentence qualification summary of this lead from the whole conversation (e.g. '40-person fintech replacing Intercom, ~800 Shopify orders/week, wants a demo this week').")
    lead_consent: bool = Field(default=False, description="Set to true only when the visitor has explicitly agreed to be contacted / share their details.")
    # Lead capture: the ask is kept apart from the reply so the code can leave
    # it out of a reply that didn't help (app.agents.lead_ask).
    lead_question: Optional[str] = Field(default=None, description="Leave empty unless your instructions tell you to ask for contact details. The one question asking the visitor for a contact detail this turn.")
    could_not_answer: bool = Field(default=False, description="Set to true when this reply does not answer the visitor's question: you say you don't know, couldn't find it, or point them elsewhere because you have no answer.")

    class Config:
        from_attributes = True

    @field_validator('lead_extra', mode='before')
    @classmethod
    def clean_lead_extra(cls, value: Any) -> Optional[List[Dict[str, str]]]:
        """Keep the usable items only, never raise: a validation error here
        would cost the turn its whole reply."""
        if isinstance(value, dict):  # {"custom_1": "40"} instead of a list of items
            value = [{"key": k, "value": v} for k, v in value.items()]
        if not isinstance(value, list):
            return None
        items = []
        for item in value:
            if isinstance(item, LeadExtraField):
                item = item.model_dump()
            if not isinstance(item, dict):
                continue
            key, val = item.get('key'), item.get('value')
            # A number reads fine as text; a list or object would be stored as its repr
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                val = str(val)
            if isinstance(key, str) and key.strip() and isinstance(val, str) and val.strip():
                items.append({'key': key.strip(), 'value': val.strip()})
        return items or None

    @model_validator(mode='before')
    @classmethod
    def normalize_fields(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize incoming fields and provide default values for missing fields."""
        if isinstance(data, dict):
            normalized = dict(data)
            
            key_mappings = {
                'requestRating': 'request_rating',
                'requestrating': 'request_rating',
                'transferToHuman': 'transfer_to_human',
                'transfertohuman': 'transfer_to_human',
                'endChat': 'end_chat',
                'endchat': 'end_chat',
                'createTicket': 'create_ticket',
                'createticket': 'create_ticket',
                'requestLeadCapture': 'request_lead_capture',
                'requestleadcapture': 'request_lead_capture',
                'transferReason': 'transfer_reason',
                'transferreason': 'transfer_reason',
                'transferDescription': 'transfer_description',
                'transferdescription': 'transfer_description',
                'endChatReason': 'end_chat_reason',
                'endchatreason': 'end_chat_reason',
                'endChatDescription': 'end_chat_description',
                'endchatdescription': 'end_chat_description',
                'ticketSummary': 'ticket_summary',
                'ticketsummary': 'ticket_summary',
                'ticketDescription': 'ticket_description',
                'ticketdescription': 'ticket_description',
                'integrationType': 'integration_type',
                'integrationtype': 'integration_type',
                'ticketId': 'ticket_id',
                'ticketid': 'ticket_id',
                'ticketStatus': 'ticket_status',
                'ticketstatus': 'ticket_status',
                'ticketpriority': 'ticket_priority',
                'content': 'message',
                # Map incoming shopifyOutput/shopify_output to the new field name
                'shopifyOutput': 'shopify_output',
                'shopifyoutput': 'shopify_output',
            }
            
            for key in list(normalized.keys()):
                if key in key_mappings:
                    normalized[key_mappings[key]] = normalized.pop(key)

            # Drop explicit nulls so each field's default applies. Models often emit
            # `"transfer_to_human": null` / `"create_ticket": null` for the flags they
            # aren't setting; without this, pydantic rejects null on the non-nullable
            # boolean fields and the whole response is discarded (losing end_chat,
            # lead_email, etc.). Optional fields default to None anyway, so dropping is safe.
            normalized = {k: v for k, v in normalized.items() if v is not None}

            # Set default values for missing fields
            if 'message' not in normalized:
                normalized['message'] = "No response generated"
            if 'transfer_to_human' not in normalized:
                normalized['transfer_to_human'] = False
            if 'end_chat' not in normalized:
                normalized['end_chat'] = False
            if 'request_rating' not in normalized:
                normalized['request_rating'] = False
            if 'create_ticket' not in normalized:
                normalized['create_ticket'] = False
                
            # Validate enum fields
            # Validate end_chat_reason
            if 'end_chat_reason' in normalized and normalized['end_chat_reason'] is not None:
                valid_reasons = [reason.value for reason in EndChatReasonType]
                if normalized['end_chat_reason'] not in valid_reasons:
                    # If invalid value, set to None
                    normalized['end_chat_reason'] = None
                    
            # Validate transfer_reason
            if 'transfer_reason' in normalized and normalized['transfer_reason'] is not None:
                valid_reasons = [reason.value for reason in TransferReasonType]
                if normalized['transfer_reason'] not in valid_reasons:
                    # If invalid value, set to None
                    normalized['transfer_reason'] = None
            
            return normalized
        return data

# Keys a model might wrap a choice in when it returns objects, not strings
_CHOICE_TEXT_KEYS = ("title", "text", "label")


class ChannelChatResponse(ChatResponse):
    """The reply schema for agents on a channel that can show tappable
    choices — the only ones whose schema offers them, so every other agent's
    output contract is unchanged."""

    # A list of plain strings: strict structured outputs handle it on every
    # provider, unlike a list of objects.
    quick_replies: Optional[List[str]] = Field(default=None, description="Leave empty unless your instructions tell you to offer choices. The short choices the customer can tap, in order.")

    @field_validator('quick_replies', mode='before')
    @classmethod
    def clean_quick_replies(cls, value: Any) -> Optional[List[str]]:
        """Keep usable options only, never raise: a validation error here
        would turn the whole reply into the generic error message."""
        if not isinstance(value, list):
            return None
        options: List[str] = []
        seen = set()
        for item in value:
            text = _choice_text(item)
            if text and text.casefold() not in seen:
                seen.add(text.casefold())
                options.append(text)
        return options[:MAX_CHOICE_OPTIONS] or None


def _choice_text(item: Any) -> str:
    """One choice as clean text: a string, or the text inside an object a
    model wrapped it in; anything else is dropped rather than shown raw."""
    if isinstance(item, dict):
        item = next((item[k] for k in _CHOICE_TEXT_KEYS if isinstance(item.get(k), str)), None)
    if not isinstance(item, str):
        return ""
    return " ".join(item.split())[:MAX_CHOICE_LENGTH]
