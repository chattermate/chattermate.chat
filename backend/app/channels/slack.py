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

import hashlib
import hmac
import json
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from typing import ClassVar, List, Optional

import httpx

from app.channels.base import ChannelAdapter, InboundMessage, SendResult
from app.channels.registry import register_adapter
from app.core.config import settings
from app.core.security import decrypt_api_key
from app.models.channels import ChannelAccount, ChannelConversation, ChannelType
from app.core.logger import get_logger
from app.core.external_urls import external_base

logger = get_logger(__name__)

SLACK_API_BASE = external_base("SLACK_API_BASE", "https://slack.com/api")
REQUEST_TIMEOUT_SECONDS = 15.0
# Reject webhook timestamps older than this (replay protection, per Slack docs)
MAX_SIGNATURE_AGE_SECONDS = 60 * 5
# Slack recommends keeping messages well under the 40k hard limit
MAX_MESSAGE_LENGTH = 12000
# The app was removed from the workspace, or its token revoked
TOKEN_REFUSED_ERRORS = frozenset({"invalid_auth", "not_authed", "account_inactive",
                                  "token_revoked", "token_expired"})

# App Home / Assistant (Agents & AI Apps) copy — kept in one place so the tone
# stays consistent across the Messages tab, the Home tab, and the sidebar.
MAX_SUGGESTED_PROMPTS = 4  # Slack caps setSuggestedPrompts at 4
ASSISTANT_READY_STATUS = "is getting ready…"
WELCOME_WITH_AGENT = (
    "Hi! I'm {agent}. 👋\n\n"
    "Ask me anything and I'll help right away — I answer from your team's "
    "knowledge and can bring in a human when you need one."
)
WELCOME_NO_AGENT = (
    "Hi! I'm ChatterMate. 👋\n\n"
    "No agent is connected to this workspace yet. Set one up in ChatterMate and "
    "I'll start answering here."
)
SUGGESTED_PROMPTS_TITLE = "Try asking:"
STARTER_PROMPTS = [
    {"title": "What can you help with?", "message": "What can you help me with?"},
    {"title": "Talk to a human", "message": "I'd like to talk to a human."},
]

# A user mention as Slack writes it in message text: <@U123> or <@U123|label>
_USER_MENTION_RE = re.compile(r"<@([A-Z0-9]+)(?:\|[^>]*)?>")
# Mentions in one message resolved to names; past this they stay as Slack wrote them
MAX_EXPANDED_MENTIONS = 10

# Bot scopes for the customer-chat use case. Keep this minimal — the
# Marketplace review asks us to justify each one, and once listed the app can
# only use approved scopes:
#   app_mentions:read  receive app_mention, so the agent answers when @mentioned
#   chat:write         post the reply and the "typing…" placeholder
#   im:history         receive message.im, so the agent answers DMs
#   users:read         users.info, so a customer shows as a name not a raw U0… id
#   channels:history   receive message.channels, so the agent follows the
#                      threads it was @mentioned in (all other messages are dropped)
#   groups:history     the same in private channels it was invited to
#   assistant:write    the Assistant sidebar's status line and suggested prompts
OAUTH_SCOPES = ("app_mentions:read,chat:write,im:history,users:read,"
                "channels:history,groups:history,assistant:write")
# Account setting: the scopes the workspace granted at its last install
GRANTED_SCOPES_SETTING = "granted_scopes"

# Channel kinds whose threads the bot follows once mentioned: public, private
_FOLLOWED_CHANNEL_TYPES = frozenset({"channel", "group"})
# Subtypes still read as a reply: "also send to channel" stays in the thread
_FOLLOW_UP_SUBTYPES = frozenset({"thread_broadcast"})

# How much of a thread the bot reads when it is brought into one: a single
# conversations.replies call. Apps outside the Slack Marketplace get one such
# call a minute, of at most 15 messages.
CATCH_UP_LIMIT = 15

# What kind of customer message a Slack event is (see _message_kind)
_MENTION = "mention"
_DM = "dm"
_THREAD_REPLY = "thread_reply"

# users.info answers per (account, user), so a busy thread doesn't look the
# same people up on every message. Only found profiles are kept.
_PROFILE_TTL_SECONDS = 60 * 60
_PROFILE_CACHE_MAX = 2000
_profiles: dict = {}

# Account setting: each top-level DM starts its own conversation, answered in
# that message's thread (like an @mention), instead of one flat DM conversation.
DM_THREADS_SETTING = "dm_threads"
# Posted once in a DM thread that opens a conversation, so a follow-up lands
# in the thread rather than starting a new request at top level
DM_THREAD_HINT = "_Reply in this thread to continue this request._"


def dm_threads_enabled(account: Optional[ChannelAccount]) -> bool:
    """Whether the workspace answers each top-level DM in its own thread."""
    return bool(account is not None and (account.settings or {}).get(DM_THREADS_SETTING))


def permissions_outdated(account: ChannelAccount) -> bool:
    """Whether the workspace was installed without some of the scopes the app
    now asks for (connected before they were added), so it must reconnect to
    get what they bring. Old installs never recorded theirs: outdated too."""
    granted = str((account.settings or {}).get(GRANTED_SCOPES_SETTING) or "").split(",")
    return not set(OAUTH_SCOPES.split(",")) <= {s.strip() for s in granted}


def bot_user_id(account: ChannelAccount) -> Optional[str]:
    """The bot's own Slack user id, stored at install; None if unreadable."""
    try:
        return json.loads(decrypt_api_key(account.encrypted_credentials)).get("bot_user_id") or None
    except Exception as e:
        logger.warning(f"Slack bot user id unreadable for account {account.id}: {e}")
        return None


def _message_kind(event: dict) -> Optional[str]:
    """An @mention, a DM, or a reply in a channel thread; None for anything
    else: bot messages (our own replies included), edits, joins, top-level
    channel messages and other events."""
    if event.get("bot_id"):
        return None
    event_type, channel_type = event.get("type"), event.get("channel_type")
    if event_type == "app_mention":
        kind = _MENTION
    elif event_type == "message" and channel_type == "im":
        kind = _DM
    elif event_type == "message" and channel_type in _FOLLOWED_CHANNEL_TYPES and event.get("thread_ts"):
        kind = _THREAD_REPLY
    else:
        return None
    subtype = event.get("subtype")
    if subtype and not (kind == _THREAD_REPLY and subtype in _FOLLOW_UP_SUBTYPES):
        return None
    return kind


def _mentions_bot(text: str, bot_id: str) -> bool:
    return any(user == bot_id for user in _USER_MENTION_RE.findall(text))


def _without_bot_mention(text: str, bot_id: Optional[str]) -> str:
    """The text without the bot's own mention. Other people's mentions stay,
    to be named (expand_inbound). With the bot unknown, every mention goes."""
    if not bot_id:
        return _USER_MENTION_RE.sub("", text).strip()
    return _USER_MENTION_RE.sub(lambda m: "" if m.group(1) == bot_id else m.group(0), text).strip()


def _cached_profile(key: tuple, now: float) -> Optional[dict]:
    entry = _profiles.get(key)
    if entry is None or now - entry[1] > _PROFILE_TTL_SECONDS:
        return None
    return dict(entry[0])


def _remember_profile(key: tuple, profile: dict, now: float) -> None:
    if len(_profiles) >= _PROFILE_CACHE_MAX:
        for stale in [k for k, (_, at) in _profiles.items() if now - at > _PROFILE_TTL_SECONDS]:
            _profiles.pop(stale, None)
        if len(_profiles) >= _PROFILE_CACHE_MAX:
            _profiles.clear()
    _profiles[key] = (dict(profile), now)

_http_client: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
    return _http_client


async def slack_api(method: str, access_token: str, payload: dict, form: bool = False) -> dict:
    # Write methods (chat.postMessage/update) accept JSON; read/query methods
    # like users.info only read args from form-encoded params.
    kwargs = {"data": payload} if form else {"json": payload}
    response = await _get_http_client().post(
        f"{SLACK_API_BASE}/{method}",
        headers={"Authorization": f"Bearer {access_token}"},
        **kwargs,
    )
    return response.json()


# --- App Home / Assistant API wrappers (Agents & AI Apps) -------------------
# All take JSON, so they go through slack_api directly. Status and prompts are
# cosmetic — failures are logged, never raised, so a hiccup can't break the flow.

async def set_assistant_status(token: str, channel_id: str, thread_ts: str, status: str) -> dict:
    """Show a transient status line (e.g. 'is thinking…') in an assistant thread."""
    data = await slack_api("assistant.threads.setStatus", token,
                           {"channel_id": channel_id, "thread_ts": thread_ts, "status": status})
    if not data.get("ok"):
        logger.debug(f"Slack assistant.threads.setStatus: {data.get('error')}")
    return data


async def set_suggested_prompts(token: str, channel_id: str, thread_ts: str,
                                prompts: List[dict], title: Optional[str] = None) -> dict:
    """Offer starter prompts in an assistant thread. `prompts` is capped at 4."""
    payload = {"channel_id": channel_id, "thread_ts": thread_ts,
               "prompts": prompts[:MAX_SUGGESTED_PROMPTS]}
    if title:
        payload["title"] = title
    data = await slack_api("assistant.threads.setSuggestedPrompts", token, payload)
    if not data.get("ok"):
        logger.debug(f"Slack assistant.threads.setSuggestedPrompts: {data.get('error')}")
    return data


async def publish_home_view(token: str, user_id: str, view: dict) -> dict:
    """Publish the App Home (Home tab) view for one user."""
    data = await slack_api("views.publish", token, {"user_id": user_id, "view": view})
    if not data.get("ok"):
        logger.error(f"Slack views.publish failed: {data.get('error')}")
    return data


# Home-tab presentation. The card is pre-resolved by the caller (photo URL
# signed) so this stays a pure, testable Block Kit builder. Per Slack's App Home
# guidance: lead with what the app does, surface the most relevant thing (the
# connected agent), keep call-to-actions minimal, link out to settings.
HOME_INSTRUCTION_MAX = 250
_STATUS_ONLINE = ":large_green_circle: Online"
_STATUS_OFFLINE = ":white_circle: Offline"
HOME_INTRO = (
    "AI customer support, right inside Slack. @mention me in a channel and I'll "
    "answer in the thread, or send me a direct message. My answers come from your "
    "team's own knowledge, and I hand off to a human when a conversation needs one."
)
HOME_HOW_TO = (
    "*How to use me*\n"
    "• @mention *ChatterMate* in any channel — I reply in the thread\n"
    "• Send me a *direct message* for a private conversation\n"
    "• Open me from the *assistant* in the top bar for a side-by-side chat"
)
HOME_NO_AGENT = (
    "*No agent connected yet*\nConnect an agent to this workspace from the "
    "ChatterMate dashboard and I'll start answering here."
)
DASHBOARD_LINK_LABEL = "Open the ChatterMate dashboard →"


def build_home_view(agent_card: Optional[dict], dashboard_url: str) -> dict:
    """Assemble the App Home view: what the app does, the connected agent, how to
    use it, and a link to the dashboard.

    `agent_card` (or None if no agent is assigned): {"name", "is_active",
    "instruction", "photo_url" | None}.
    """
    blocks: List[dict] = [
        {"type": "header", "text": {"type": "plain_text", "text": "ChatterMate", "emoji": True}},
        {"type": "section", "text": {"type": "mrkdwn", "text": HOME_INTRO}},
        {"type": "divider"},
    ]

    if agent_card:
        status = _STATUS_ONLINE if agent_card.get("is_active") else _STATUS_OFFLINE
        header: List[dict] = []
        if agent_card.get("photo_url"):
            header.append({"type": "image", "image_url": agent_card["photo_url"],
                           "alt_text": agent_card["name"]})
        header.append({"type": "mrkdwn", "text": f"*{agent_card['name']}*  ·  {status}"})
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "*Connected agent*"}})
        blocks.append({"type": "context", "elements": header})

        instruction = (agent_card.get("instruction") or "").strip()
        if instruction:
            if len(instruction) > HOME_INSTRUCTION_MAX:
                instruction = instruction[:HOME_INSTRUCTION_MAX - 1].rstrip() + "…"
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": instruction}})
    else:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": HOME_NO_AGENT}})

    blocks.append({"type": "divider"})
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": HOME_HOW_TO}})
    # A markdown link, not a Block Kit button — link buttons still require
    # Interactivity to be enabled, which this app intentionally leaves off.
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"<{dashboard_url}|{DASHBOARD_LINK_LABEL}>"}})

    return {"type": "home", "blocks": blocks}


# Placeholder "typing…" message ts per (account, conversation) — set by
# send_typing, consumed by send_text which edits it into the real reply.
# In-memory is fine: a message's send_typing + send_text run in the same
# background task / worker. Each entry is (ts, created_at); stale entries are
# pruned so a bypassed send_text (e.g. AI error, empty reply) can't leak them.
_typing_placeholders: dict = {}
# A placeholder is only useful for the seconds between typing and the reply;
# anything older is a leak from a path that never called send_text.
_PLACEHOLDER_TTL_SECONDS = 300


def _prune_placeholders(now: float) -> None:
    stale = [key for key, (_, created) in _typing_placeholders.items()
             if now - created > _PLACEHOLDER_TTL_SECONDS]
    for key in stale:
        _typing_placeholders.pop(key, None)


def verify_slack_signature(headers: dict, raw_body: bytes) -> bool:
    """Validate X-Slack-Signature (v0 HMAC-SHA256 over 'v0:{ts}:{body}') with
    replay protection. Fails closed when SLACK_SIGNING_SECRET is unset."""
    signing_secret = settings.SLACK_SIGNING_SECRET
    timestamp = headers.get("x-slack-request-timestamp", "")
    signature = headers.get("x-slack-signature", "")
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > MAX_SIGNATURE_AGE_SECONDS:
            return False
    except ValueError:
        return False
    base = f"v0:{timestamp}:".encode() + raw_body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


class SlackAdapter(ChannelAdapter):
    """Slack as a customer messaging channel on the unified stack.

    Conversation keying: @mentions in channels use `{channel}:{thread_ts}` so
    each thread is its own conversation and replies stay in-thread. Later
    replies in that thread without a mention carry the same key, marked as
    follow-ups: the webhook keeps them only for a thread already followed. DMs to the
    bot use the IM channel id (one continuous conversation, like Telegram), or,
    with the account's dm_threads setting on, `{channel}:{ts}` per top-level DM
    so every request gets its own thread.
    """

    channel_type: ClassVar[str] = ChannelType.SLACK.value
    max_text_length: ClassVar[Optional[int]] = MAX_MESSAGE_LENGTH
    supports_edit: ClassVar[bool] = True
    shared_conversations: ClassVar[bool] = True

    def one_person_only(self, conversation: ChannelConversation) -> bool:
        """A direct message (Slack's DM ids start with D), not a channel thread."""
        channel, _ = self._split_conversation(conversation.external_conversation_id)
        return channel.startswith("D")

    async def verify_webhook(self, headers: dict, raw_body: bytes, account: Optional[ChannelAccount]) -> bool:
        return verify_slack_signature(headers, raw_body)

    def carries_message(self, payload: dict) -> bool:
        """Whether a callback may hold a customer message: a check that needs
        no workspace, so bot echoes and channel chatter cost no lookup."""
        return _message_kind(payload.get("event") or {}) is not None

    def parse_inbound(self, payload: dict, thread_dms: bool = False,
                      bot_user_id: Optional[str] = None) -> List[InboundMessage]:
        """Normalize an Events API callback. Handles app_mention, direct
        messages and replies in channel threads; bot echoes, edits, and other
        subtypes yield nothing.

        `thread_dms` (the account's dm_threads setting) makes each top-level
        DM its own conversation, answered in that message's thread.
        `bot_user_id` (the bot's own Slack user) is needed for thread replies:
        one that mentions the bot also arrives as app_mention, which handles
        it, so this copy is dropped. Without it no thread reply is kept."""
        event = payload.get("event") or {}
        team_id = payload.get("team_id", "")

        kind = _message_kind(event)
        if kind is None:
            return []
        raw_text = event.get("text") or ""
        if kind == _THREAD_REPLY and (not bot_user_id or _mentions_bot(raw_text, bot_user_id)):
            return []
        is_mention, is_dm = kind == _MENTION, kind == _DM

        text = _without_bot_mention(raw_text, bot_user_id)
        if not text:
            return []

        channel = event.get("channel", "")
        ts = event.get("ts", "")
        starts_thread = False
        if is_mention or kind == _THREAD_REPLY or thread_dms:
            # The message opens its own thread unless it is a reply in one
            thread_ts = event.get("thread_ts") or ts
            conversation_id = f"{channel}:{thread_ts}"
            starts_thread = is_dm and not event.get("thread_ts")
        elif event.get("thread_ts"):
            # Assistant-sidebar messages are DMs that carry the assistant thread's
            # ts; key by thread so the reply posts back into that thread. Plain
            # DMs have no thread_ts and stay one continuous conversation.
            conversation_id = f"{channel}:{event['thread_ts']}"
        else:
            conversation_id = channel

        timestamp = None
        try:
            timestamp = datetime.fromtimestamp(float(ts), tz=timezone.utc)
        except (TypeError, ValueError):
            pass

        return [InboundMessage(
            external_account_id=team_id,
            external_conversation_id=conversation_id,
            external_user_id=str(event.get("user", "")),
            external_message_id=payload.get("event_id") or ts,
            text=text,
            timestamp=timestamp,
            starts_thread=starts_thread,
            thread_follow_up=kind == _THREAD_REPLY,
            # A reply in a thread under way: if it opens a new chat (a mention
            # bringing the bot in, or the requester reopening a closed one),
            # the chat starts with what was said before it
            catch_up_before=ts if (is_mention or kind == _THREAD_REPLY)
            and event.get("thread_ts") not in (None, ts) else None,
        )]

    async def expand_inbound(self, account: ChannelAccount, inbound: InboundMessage) -> InboundMessage:
        """Name the people a message mentions: <@U123> becomes @Ada Lovelace,
        for the inbox and the AI alike. A user that can't be looked up keeps
        Slack's form."""
        users = list(dict.fromkeys(_USER_MENTION_RE.findall(inbound.text or "")))[:MAX_EXPANDED_MENTIONS]
        if not users:
            return inbound
        names = {user: (await self.fetch_profile(account, user)).get("name") for user in users}

        def named(match: re.Match) -> str:
            name = names.get(match.group(1))
            return f"@{name}" if name else match.group(0)

        return replace(inbound, text=_USER_MENTION_RE.sub(named, inbound.text))

    async def on_conversation_started(self, account: ChannelAccount, conversation: ChannelConversation,
                                      inbound: InboundMessage) -> None:
        """Tell the customer to reply in the thread a top-level DM just opened.
        Channel-only and cosmetic: a failure is logged, never raised."""
        if not inbound.starts_thread:
            return
        channel, thread_ts = self._split_conversation(conversation.external_conversation_id)
        try:
            data = await slack_api("chat.postMessage", self._access_token(account),
                                   {"channel": channel, "thread_ts": thread_ts,
                                    "text": DM_THREAD_HINT, "mrkdwn": True})
            if not data.get("ok"):
                logger.debug(f"Slack thread hint not posted: {data.get('error')}")
        except Exception as e:
            logger.debug(f"Slack thread hint failed (non-critical): {e}")

    async def catch_up(self, account: ChannelAccount, inbound: InboundMessage) -> List[InboundMessage]:
        """The thread up to the message that opened this chat (the mention
        that brought the bot in, or the requester reopening it): the first
        CATCH_UP_LIMIT messages from its start (one call, see CATCH_UP_LIMIT),
        without bots' messages or edits and joins. A failure — the workspace
        hasn't granted channels:history yet, a rate limit, the bot not in the
        channel — gives nothing: the mention is answered all the same."""
        if not inbound.catch_up_before:
            return []
        channel, thread_ts = self._split_conversation(inbound.external_conversation_id)
        if not thread_ts:
            return []
        try:
            data = await slack_api("conversations.replies", self._access_token(account),
                                   {"channel": channel, "ts": thread_ts, "latest": inbound.catch_up_before,
                                    "inclusive": "false", "limit": CATCH_UP_LIMIT}, form=True)
        except Exception as e:
            logger.debug(f"Slack thread catch-up failed: {e}")
            return []
        if not data.get("ok"):
            logger.debug(f"Slack thread catch-up refused: {data.get('error')}")
            return []
        bot_id = bot_user_id(account)
        earlier = [self._earlier_message(inbound, message, bot_id) for message in data.get("messages") or []]
        return [message for message in earlier if message is not None][:CATCH_UP_LIMIT]

    @staticmethod
    def _earlier_message(inbound: InboundMessage, message: dict, bot_id: Optional[str]) -> Optional[InboundMessage]:
        """One message from conversations.replies as a person's message in
        the thread, or None for anything else."""
        ts, user = str(message.get("ts") or ""), str(message.get("user") or "")
        if message.get("bot_id") or message.get("subtype") not in (None, *_FOLLOW_UP_SUBTYPES) or not user:
            return None
        try:
            # Slack's latest is exclusive already; a message at or after the
            # mention would be one the mention event itself brings
            if float(ts) >= float(inbound.catch_up_before):
                return None
            timestamp = datetime.fromtimestamp(float(ts), tz=timezone.utc)
        except ValueError:
            return None
        text = _without_bot_mention(message.get("text") or "", bot_id)
        if not text:
            return None
        return InboundMessage(external_account_id=inbound.external_account_id,
                              external_conversation_id=inbound.external_conversation_id,
                              external_user_id=user, external_message_id=ts, text=text,
                              timestamp=timestamp, thread_history=True)

    async def fetch_profile(self, account: ChannelAccount, external_user_id: str) -> dict:
        """Resolve the Slack user's real name (and email, if the scope allows)
        via users.info so customers show as a name, not a raw U0… id. A found
        profile is reused for an hour (see _profiles)."""
        key = (str(account.id), external_user_id)
        now = time.time()
        cached = _cached_profile(key, now)
        if cached is not None:
            return cached
        try:
            data = await slack_api("users.info", self._access_token(account),
                                   {"user": external_user_id}, form=True)
            if not data.get("ok"):
                return {}
            user = data.get("user") or {}
            profile = user.get("profile") or {}
            name = (user.get("real_name") or profile.get("display_name")
                    or profile.get("real_name"))
            found = {"name": name or None, "email": profile.get("email")}
            _remember_profile(key, found, now)
            return found
        except Exception as e:
            logger.error(f"Slack users.info failed: {e}")
            return {}

    async def send_typing(self, account: ChannelAccount, conversation: ChannelConversation) -> None:
        # Slack has no bot typing indicator; post a placeholder we later edit
        # into the real reply so the customer sees an immediate "typing…".
        channel, thread_ts = self._split_conversation(conversation.external_conversation_id)
        payload = {"channel": channel, "text": "_typing…_", "mrkdwn": True}
        if thread_ts:
            payload["thread_ts"] = thread_ts
        try:
            _prune_placeholders(time.time())
            data = await slack_api("chat.postMessage", self._access_token(account), payload)
            if data.get("ok"):
                _typing_placeholders[self._placeholder_key(account, conversation)] = (data["ts"], time.time())
        except Exception as e:
            logger.debug(f"Slack typing placeholder failed (non-critical): {e}")

    async def edit_text(self, account: ChannelAccount, conversation: ChannelConversation,
                        external_message_id: str, text: str) -> SendResult:
        channel, _ = self._split_conversation(conversation.external_conversation_id)
        try:
            data = await slack_api("chat.update", self._access_token(account),
                                   {"channel": channel, "ts": external_message_id, "text": text})
            if not data.get("ok"):
                return SendResult(ok=False, error=str(data.get("error") or "chat.update failed"))
            return SendResult(ok=True, external_message_id=external_message_id)
        except Exception as e:
            logger.error(f"Slack edit failed: {e}")
            return SendResult(ok=False, error=str(e))

    async def send_text(self, account: ChannelAccount, conversation: ChannelConversation, text: str) -> SendResult:
        channel, thread_ts = self._split_conversation(conversation.external_conversation_id)
        token = self._access_token(account)

        # If we posted a "typing…" placeholder, edit it into the reply
        entry = _typing_placeholders.pop(self._placeholder_key(account, conversation), None)
        placeholder_ts = entry[0] if entry else None
        if placeholder_ts:
            try:
                data = await slack_api("chat.update", token,
                                       {"channel": channel, "ts": placeholder_ts, "text": text})
                if data.get("ok"):
                    return SendResult(ok=True, external_message_id=str(data.get("ts", "")))
                # Update failed (e.g. placeholder deleted) — remove the stale
                # "typing…" so we don't leave it beside the fresh reply.
                await slack_api("chat.delete", token, {"channel": channel, "ts": placeholder_ts})
            except Exception as e:
                logger.debug(f"Slack chat.update failed, posting new message: {e}")

        payload = {"channel": channel, "text": text}
        if thread_ts:
            payload["thread_ts"] = thread_ts
        try:
            data = await slack_api("chat.postMessage", token, payload)
            if not data.get("ok"):
                return SendResult(ok=False, error=str(data.get("error") or "chat.postMessage failed"),
                                  auth_failed=data.get("error") in TOKEN_REFUSED_ERRORS)
            return SendResult(ok=True, external_message_id=str(data.get("ts", "")))
        except Exception as e:
            logger.error(f"Slack send failed: {e}")
            return SendResult(ok=False, error=str(e))

    def format_outbound(self, markdown: str) -> str:
        # Slack mrkdwn uses single markers: **bold** -> *bold*
        return markdown.replace("**", "*")[:MAX_MESSAGE_LENGTH]

    @staticmethod
    def _placeholder_key(account: ChannelAccount, conversation: ChannelConversation) -> tuple:
        return (str(account.id), conversation.external_conversation_id)

    @staticmethod
    def _split_conversation(conversation_id: str) -> tuple[str, Optional[str]]:
        if ":" in conversation_id:
            channel, thread_ts = conversation_id.split(":", 1)
            return channel, thread_ts
        return conversation_id, None

    @staticmethod
    def _access_token(account: ChannelAccount) -> str:
        return json.loads(decrypt_api_key(account.encrypted_credentials))["access_token"]


register_adapter(SlackAdapter())
