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

from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.channels.constants import DEFAULT_TEMPLATE_LANGUAGE
from app.channels.credentials import fits_in_header, stray_character_message


class ChannelAccountOut(BaseModel):
    """Connected channel account as exposed to the settings UI (no secrets)."""
    id: UUID
    channel_type: str
    external_account_id: str
    display_name: Optional[str] = None
    is_active: bool
    agent_id: Optional[UUID] = None   # agent currently routed to this account
    created_at: Optional[datetime] = None
    # For channels the customer must point at us (email inbound-parse, SMS,
    # Meta accounts from the customer's own app): the exact webhook URL to
    # configure on their provider, and the verify token Meta asks for.
    webhook_url: Optional[str] = None
    # The platform refused the account's credentials; replies fail until the
    # account is reconnected
    needs_reconnect: bool = False
    # WhatsApp: why Meta will not let this connected number send (it refused
    # to register it, or its account is blocked); replies fail until it's fixed
    send_problem: Optional[str] = None
    # What to do about send_problem, in plain words (None while it can send)
    send_problem_advice: Optional["SendProblemAdviceOut"] = None
    # WhatsApp: what the number can do, from Meta's fields on it (None until read)
    number_status: Optional["NumberStatusOut"] = None
    # WhatsApp: the owner also answers on this number in the WhatsApp Business app
    phone_app: bool = False
    webhook_verify_token: Optional[str] = None
    # WhatsApp from the customer's own app: whether Meta took our per-number
    # callback (else the customer sets the URL and token by hand)
    webhook_auto_configured: Optional[bool] = None
    # Slack: each top-level DM starts its own conversation in its own thread
    dm_threads: Optional[bool] = None
    # Slack: installed before the app asked for some of its scopes, so a
    # reconnect is needed for what they bring (following threads); replies
    # still work, unlike needs_reconnect
    permissions_outdated: Optional[bool] = None
    # Email: how mail reaches the inbox and whether it has (admins only)
    email: Optional["EmailStatusOut"] = None

    class Config:
        from_attributes = True


class EmailCheckOut(BaseModel):
    """A forwarding test in flight."""
    sent_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class EmailForwardCodeOut(BaseModel):
    """What the mail provider sent to the forwarding address to confirm it: a
    code to type in (older Gmail), a link to open (Gmail now), or the email
    itself when it was neither."""
    code: Optional[str] = None
    confirm_url: Optional[str] = None
    confirmed_at: Optional[datetime] = None  # ChatterMate pressed Confirm on the link for the user
    message: Optional[str] = None  # the email as it came, when it had neither: show it to the user
    provider: str
    received_at: datetime


class EmailStatusOut(BaseModel):
    """An email inbox's inbound path, for the setup screen and the CLI."""
    inbound_mode: str                       # 'hosted' | 'webhook'
    forward_address: Optional[str] = None   # hosted: the address to forward to
    webhook_url: Optional[str] = None       # webhook: the URL to post mail to
    state: Optional[str] = None             # 'receiving' | 'waiting' | None (not tracked)
    verified_at: Optional[datetime] = None
    last_inbound_at: Optional[datetime] = None
    address_verified: bool
    check: Optional[EmailCheckOut] = None
    forward_code: Optional[EmailForwardCodeOut] = None
    send_mode: str                          # 'smtp' | 'hosted' | 'platform'
    from_address: str                       # what customers see replies come from
    reply_to: Optional[str] = None
    hint: Optional[str] = None              # a HINT_* code from app.channels.email_state
    hosting_available: bool                 # the server runs hosted addresses


class EmailCheckSentOut(BaseModel):
    sent_to: str
    expires_at: datetime


class SendProblemAdviceOut(BaseModel):
    """How to fix what stops a number sending, from whatsapp_send_problems."""
    code: Optional[str] = None     # Meta's error code
    title: str
    meta_side: str                 # the fix is in the business's own Meta account
    meta_message: str              # Meta's own words
    steps: List[str]
    notes: List[str]
    action_label: str
    action_url: str
    help_url: str
    reconnect: bool                # the fix ends with reconnecting in ChatterMate


class NumberStatusOut(BaseModel):
    """What a WhatsApp number can do, from whatsapp_number_status."""
    state: str                     # ready | test | pending | limited | blocked
    headline: str
    details: List[str]
    test_number: bool
    quality_rating: Optional[str] = None
    messaging_limit_tier: Optional[str] = None
    name_status: Optional[str] = None
    display_phone_number: Optional[str] = None
    checked_at: Optional[datetime] = None


ChannelAccountOut.model_rebuild()


class SlackSettingsRequest(BaseModel):
    """Slack workspace options the settings UI can change."""
    dm_threads: bool


class TelegramConnectRequest(BaseModel):
    bot_token: str


def pasted_credential(value: str, label: str, required: bool = True) -> str:
    """A token or secret pasted from a provider's console, trimmed, and
    refused by name when copying dragged in a character that can't be part
    of it (see fits_in_header) or left nothing but spaces."""
    value = value.strip()
    if not fits_in_header(value):
        raise ValueError(stray_character_message(label))
    if required and not value:
        raise ValueError(f"The {label} is required.")
    return value


class OwnMetaAppSecret(BaseModel):
    """The secret of the customer's own Meta app, for manual credentials:
    Meta signs that app's webhooks with it, so a token from the customer's
    app is refused without it. Only a token from ChatterMate's own app (a
    one-click account reconnected by hand) needs none. Blank means not given."""
    app_secret: Optional[str] = None

    @field_validator("app_secret")
    @classmethod
    def _blank_is_none(cls, value: Optional[str]) -> Optional[str]:
        return pasted_credential(value or "", "app secret", required=False) or None


class WhatsAppConnectRequest(OwnMetaAppSecret):
    """Manual WhatsApp Cloud API credentials, from the customer's own Meta app."""
    phone_number_id: str
    access_token: str
    waba_id: Optional[str] = None
    display_name: Optional[str] = None

    @field_validator("access_token")
    @classmethod
    def _check_token(cls, value: str) -> str:
        return pasted_credential(value, "access token")


class MessengerConnectRequest(OwnMetaAppSecret):
    page_id: str
    page_access_token: str
    display_name: Optional[str] = None

    @field_validator("page_access_token")
    @classmethod
    def _check_token(cls, value: str) -> str:
        return pasted_credential(value, "Page access token")


class InstagramConnectRequest(OwnMetaAppSecret):
    """An Instagram professional account through its linked Facebook Page's
    token, from ChatterMate's app or the customer's own."""
    ig_id: str
    page_access_token: str
    display_name: Optional[str] = None

    @field_validator("page_access_token")
    @classmethod
    def _check_token(cls, value: str) -> str:
        return pasted_credential(value, "Page access token")


class TemplateSendRequest(BaseModel):
    """Reopen an expired WhatsApp window with an approved template."""
    session_id: UUID
    template_name: str
    language: str = DEFAULT_TEMPLATE_LANGUAGE
    components: Optional[list] = None


class OutboundConversationRequest(BaseModel):
    """Start a WhatsApp conversation with a phone number — the customer has
    not messaged us; an approved template is the only thing Meta will deliver.

    customer_id links the conversation to a person the agent picked in People;
    without it the customer is resolved by phone or created. customer_name
    only names a newly created person (never renames an existing one)."""
    to: str
    template_name: str
    language: str = DEFAULT_TEMPLATE_LANGUAGE
    components: Optional[list] = None
    customer_id: Optional[UUID] = None
    customer_name: Optional[str] = None


class OutboundConversationOut(BaseModel):
    """The session the outbound send created (or reused): everything else —
    the inbox thread, template resend, AI takeover on reply — keys off it."""
    session_id: UUID


class EmbeddedSignupRequest(BaseModel):
    """What WhatsApp's Embedded Signup hands back: a short-lived code to trade
    for the customer's business token, and the assets it created when the
    browser heard about them. Without them the server reads them from Meta
    (see whatsapp_signup_assets).

    redirect_uri: the callback a signup run in our own popup used, which the
    code is bound to; none when it ran through the JS SDK."""
    code: str
    waba_id: Optional[str] = None
    phone_number_id: Optional[str] = None
    display_name: Optional[str] = None
    redirect_uri: Optional[str] = None


class SignupSessionIn(BaseModel):
    """What Meta's window told the page about a WhatsApp signup it set up
    (the server reads them from the signup when it never heard)."""
    waba_id: Optional[str] = Field(None, pattern=r"^\d{1,32}$")
    phone_number_id: Optional[str] = Field(None, pattern=r"^\d{1,32}$")
    # An extension's signup that set up a number the ordinary way, not the one it offers
    ordinary: bool = False


class WhatsAppNumberOption(BaseModel):
    """A number a signup can be for, as the picker shows it (services/whatsapp_number_pick)."""
    id: str
    number: str
    name: str
    # Its WhatsApp Business Account's name, to tell numbers on several apart
    account: str
    # ready, connected (here: choosing it reconnects it), elsewhere (another workspace's), not_verified
    status: str
    name_in_review: bool = False


class WhatsAppNumberPickRequest(BaseModel):
    """The number the person chose from a signup's (services/whatsapp_number_pick)."""
    pick_id: str = Field(..., pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    phone_number_id: str = Field(..., pattern=r"^\d{1,32}$")


class MessengerSignupRequest(BaseModel):
    """The code Facebook Login for Business hands back. Unlike WhatsApp's
    Embedded Signup it names no assets — the Pages are ours to look up.

    redirect_uri is the OAuth callback URL the login popup used; the code is
    bound to it, so the token exchange must send the exact same value back. The
    client owns it (it must also be a registered Valid OAuth Redirect URI)."""
    code: str
    redirect_uri: str


class InstagramLoginRequest(BaseModel):
    """What Instagram Business Login hands back. No Page and no asset ids — the
    token itself identifies the single account that signed in, so unlike the
    Messenger flow there is nothing to list or pick.

    redirect_uri is the OAuth callback the popup used; the code is bound to it,
    so the token exchange must send the exact same value back."""
    code: str
    redirect_uri: str
    display_name: Optional[str] = None


class MessengerPageOut(BaseModel):
    """A Page offered in the picker. Its access token is deliberately absent:
    it travels back inside the opaque signup_token instead."""
    id: str
    name: str


class MessengerSignupPagesOut(BaseModel):
    """Step 1's result: the Pages to choose from, plus an opaque token that
    carries their access tokens (encrypted) into step 2."""
    pages: list[MessengerPageOut]
    signup_token: str
    # Set when a Page ticked in Meta's popup couldn't be offered: which one and
    # how to fix it, so the picker can say why it's missing
    unavailable_notice: Optional[str] = None


class MessengerSignupConnectRequest(BaseModel):
    """Step 2: the Page picked out of step 1's list. page_id is a selector into
    that list, not a credential — the token is the one we sealed."""
    signup_token: str
    page_id: str
    display_name: Optional[str] = None


class EmbeddedSignupConfigOut(BaseModel):
    """Tells the connect UI whether to offer Embedded Signup. Everything but
    `enabled` is None when it isn't, so nothing leaks to orgs without it."""
    enabled: bool
    config_id: Optional[str] = None
    # Messenger only: the business-portfolio login, for Pages the person has
    # no role on (see META_MESSENGER_BUSINESS_CONFIG_ID)
    business_config_id: Optional[str] = None
    app_id: Optional[str] = None
    graph_version: str
    # Where Facebook's login dialog is opened
    dialog_base: str


class TemplateOut(BaseModel):
    """A message template as it exists on the customer's WhatsApp Business
    Account. Only APPROVED templates can actually be sent."""
    id: Optional[str] = None
    name: str
    status: Optional[str] = None
    category: Optional[str] = None
    language: Optional[str] = None
    components: Optional[list] = None


class TemplateLibraryOut(BaseModel):
    """A deep link into Meta's Template Library for one WhatsApp Business
    Account — which is where templates get written. We list and send them; Meta
    authors them."""
    url: str


class AgentChannelConfigRequest(BaseModel):
    agent_id: UUID
    is_active: bool = True


class EmailSmtpFields(BaseModel):
    """Optional per-inbox outbound SMTP. When omitted, replies use the hosted
    address or the platform SMTP. Provide these to send from the inbox's own
    domain with correct SPF/DKIM alignment."""
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    from_email: Optional[str] = None   # defaults to inbound_address
    smtp_use_ssl: Optional[bool] = None  # None = auto (port 465 → implicit TLS)


# Longer is cut down when cleaned; this only bounds the input
ADDRESS_NAME_MAX = 64


class EmailConnectRequest(EmailSmtpFields):
    inbound_address: str      # e.g. support@acme.com (the address customers write to)
    display_name: Optional[str] = None
    # 'hosted' (forward to an address we run) or 'webhook' (an inbound-parse
    # provider posts mail). Default: hosted when the server runs it.
    inbound_mode: Optional[Literal["hosted", "webhook"]] = None
    # Hosted: the forwarding address's name the business chose (name@domain);
    # None makes one up
    address_name: Optional[str] = Field(None, max_length=ADDRESS_NAME_MAX)


class EmailAddressNameOut(BaseModel):
    """A forwarding address's name, checked: see EmailHosting.check_name."""
    name: str
    address: str
    available: bool
    kept: bool = False
    suffixed: bool = False
    reason: Optional[str] = None
    message: Optional[str] = None
    suggestion: Optional[str] = None


class EmailSendingRequest(EmailSmtpFields):
    """How replies go out: 'smtp' (the inbox's own server, fields required)
    or 'default' (the hosted address, else the platform's)."""
    mode: Literal["smtp", "default"]

class SmsConnectRequest(BaseModel):
    provider: str                      # 'twilio' | 'vonage' | 'messagebird' | ...
    phone_number: str                  # sender number / id
    credentials: dict = {}             # provider-specific secrets

    @field_validator("credentials")
    @classmethod
    def _check_credentials(cls, value: dict) -> dict:
        # Provider SDKs send these as Basic auth or headers too; blanks stay
        # for the provider's own required-field check
        return {key: pasted_credential(secret, key.replace("_", " "), required=False)
                if isinstance(secret, str) else secret
                for key, secret in value.items()}


class SmsProviderInfo(BaseModel):
    name: str
    label: str
    fields: list                       # [{key,label,secret,optional}] for the UI


class LineConnectRequest(BaseModel):
    channel_secret: str
    channel_access_token: str

    @field_validator("channel_secret")
    @classmethod
    def _check_secret(cls, value: str) -> str:
        return pasted_credential(value, "channel secret")

    @field_validator("channel_access_token")
    @classmethod
    def _check_token(cls, value: str) -> str:
        return pasted_credential(value, "channel access token")
