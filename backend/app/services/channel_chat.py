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

import uuid
from dataclasses import replace
from datetime import datetime, timezone
from typing import NamedTuple, Optional

from sqlalchemy.orm import Session

from app.agents.chat_agent import ChatAgent, ChatResponse
from app.channels import InboundMessage, ChannelInteraction, get_adapter
from app.channels.app_hooks import HandledBy
from app.channels.base import InteractiveMessage
from app.channels.constants import MessageSource
from app.channels.interactive import from_options
from app.channels.interactive_limits import InteractiveLimits
from app.core.security import decrypt_api_key
from app.core.logger import get_logger
from app.database import close_session, release_connection, session_off_loop
from app.models.channels import ChannelAccount
from app.models.session_to_agent import SessionStatus
from app.repositories.agent import AgentRepository
from app.repositories.ai_config import AIConfigRepository
from app.repositories.chat import ChatRepository
from app.repositories.customer import CustomerRepository
from app.utils.phone import normalize_msisdn
from app.repositories.channels import (
    ChannelAccountRepository,
    ChannelConversationRepository,
    AgentChannelConfigRepository,
)
from app.repositories.channels.conversations import external_ids
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services import ai_pause, customer_memory
from app.services.app_first_routing import announce_inbound, app_claims, button_reply, text_reply
from app.services.channel_opt_outs import opt_out_reply
from app.services.delivery_failures import report_delivery_failure
from app.services.chat_notifications import (
    notify_customer_message, notify_new_channel_chat_once, notify_team_chat_waits, team_not_yet_notified,
)
from app.services.agent_offline import should_tell_offline, tell_customer_agent_offline
from app.services.human_routing import HUMAN_ONLY_ACK, notify_customer
from app.services.lead_capture import record_lead_from_response
from app.utils.customer_names import is_placeholder_name, placeholder_name
from app.services.conversation_token import VERIFIED_SCOPE
from app.services.agent_rooms import USER_MESSAGE, relay_stored_message
from app.services.ai_access import plan_allows_ai, tell_customer_ai_is_off
from app.services.business_message import business_message_context
from app.services.thread_context import thread_context
from app.services.channel_replies import inbound_attributes, reply_text
from app.services.message_delivery import DeliveryResult, deliver_to_customer
from app.services.missed_messages import UNSEEN_BY_AI, missed_context, remember_unsent_reply
from app.services.reply_ui import MEDIA_KEY
from app.services.channel_task_limit import channel_task
from app.services.waiting_for_team import ai_answers_while_waiting, person_has_it_now

logger = get_logger(__name__)


@channel_task
async def process_channel_message(account_id, inbound: InboundMessage) -> None:
    """Process one inbound customer message from an external channel.

    Channel-agnostic core shared by every webhook route: resolves the
    customer and session, stores the message, runs the AI agent (or relays
    to the handling human), and delivers the reply through the channel's
    adapter. Runs from a BackgroundTask with its own DB session.
    """
    db = await session_off_loop()
    try:
        account_repo = ChannelAccountRepository(db)
        account = account_repo.get_by_id(account_id)
        if account is None or not account.is_active:
            logger.warning(f"Ignoring message for missing/inactive channel account {account_id}")
            return

        adapter = get_adapter(account.channel_type)

        # With no agent assigned the message still reaches the team's inbox;
        # only the AI stays out of it (see agent_uses_ai below).
        agent_id = AgentChannelConfigRepository(db).get_active_agent_id(account.id)
        if agent_id is None:
            logger.info(f"No agent assigned to {account.channel_type} account {account.id}; "
                        f"queueing the message for the team")

        # A reply in a followed thread that doesn't mention the bot: the
        # person who mentioned it is answered as in a DM; anyone else's reply
        # is only kept, in a chat still open
        if inbound.thread_follow_up:
            open_chat = ChannelConversationRepository(db).get_active(account.id, inbound.external_conversation_id)
            if open_chat is not None and open_chat.external_user_id != inbound.external_user_id:
                await _record_thread_participant(db, adapter, account, open_chat, inbound)
                return
            if open_chat is None and not _requester_reopens(db, account, inbound):
                return

        org_id = str(account.organization_id)
        customer_id = _get_or_create_customer(db, account, inbound, org_id)
        session_record, conversation, is_new_session = _get_or_create_session(
            db, account, inbound, agent_id, customer_id, org_id
        )
        session_id = str(session_record.session_id)
        if is_new_session and adapter is not None:
            await adapter.on_conversation_started(account, conversation, inbound)

        # Merge channel-specific per-conversation state (e.g. email threading
        # headers) so outbound replies can use it.
        if adapter is not None:
            state = adapter.conversation_state(inbound)
            if state:
                ChannelConversationRepository(db).merge_extra(conversation, state)

        # An agent that doesn't answer with AI (Offline, AI replies off, or no
        # agent assigned) answers nothing — the chat waits in the inbox for
        # someone to pick it up, so it takes the same path as one a human
        # already holds.
        agent = AgentRepository(db).get_agent(agent_id) if agent_id is not None else None
        agent_uses_ai = agent is not None and agent.answers_with_ai
        # The plan can switch the AI off too, for this message only: the
        # conversation stays as it is, so the AI is back as soon as it's allowed
        ai_config = AIConfigRepository(db).get_active_config(account.organization_id)
        plan_allows = ai_config is None or plan_allows_ai(db, org_id, ai_config.model_type, on_channel=True,
                                                            channel=account.channel_type)
        ai_replies_enabled = agent_uses_ai and plan_allows
        # Handed over by this agent, nobody on it yet: it answers on meanwhile
        ai_fills_the_wait = (ai_replies_enabled and ai_answers_while_waiting(session_record)
                             and str(session_record.agent_id) == str(agent_id))
        # Buttons are the agent's choice (off unless turned on), where the
        # channel can show them
        choice_limits = (adapter.choice_limits_for(conversation)
                         if adapter is not None and agent is not None and agent.channel_quick_replies else None)

        # Everything from here waits on outside services (the app, the
        # platform, the model). Give back the request connection slot taken
        # above: what's left reads and writes briefly as it goes.
        release_connection(db)

        # If the customer still has a synthesized placeholder name, resolve the
        # real one via the platform API — only then, not on every message.
        if adapter is not None:
            await _enrich_customer_name(db, adapter, account, inbound, customer_id)
            inbound = await adapter.expand_inbound(account, inbound)
            # Someone else in a shared thread mentioned the bot: answered, but
            # their words aren't the customer's
            if adapter.shared_conversations and conversation.external_user_id != inbound.external_user_id:
                inbound = replace(inbound, thread_author=await _thread_author(adapter, account, inbound))
            if is_new_session and inbound.catch_up_before:
                await _catch_up_thread(db, adapter, account, session_record, inbound)

        # An installed extension (an external app) may answer first. Its reply
        # can land while we wait, so the customer's message keeps the time it
        # arrived and still sorts before it.
        received_at = datetime.now(timezone.utc)
        # Answered by the business itself, whoever holds the chat (no AI reply
        # spent): STOP or START, a tap on a button it owns, a code or keyword
        reply = opt_out_reply(db, account, inbound)
        if reply is None:
            reply = await button_reply(db, account, session_record, customer_id, inbound, received_at)
        if reply is None:
            reply = await text_reply(db, account, session_record, customer_id, inbound, received_at)
        # The team is answering from the channel's own app, so nothing here does
        paused = ai_pause.is_paused_now(db, session_id)
        handled_by_app = (reply is not None
                          or not paused
                          and await app_claims(db, account, session_record, customer_id, inbound, received_at))
        if handled_by_app:
            await _keep_app_handled(db, adapter, account, session_record, inbound, agent_id,
                                    customer_id, org_id, received_at)
            if reply:
                await notify_customer(db, session_record, reply, channels_only=True)
            return

        # Said to the team where they are already answering: only kept here
        if paused and session_record.user_id is None:
            stored = _store_customer_message(db, inbound, session_record, agent_id,
                                             customer_id, org_id, account, unseen_by_ai=True)
            await relay_stored_message(session_record, stored, USER_MESSAGE)
            await announce_inbound(account, session_record, customer_id, inbound,
                                   HandledBy.HUMAN, received_at)
            return

        # From here the team (AI or inbox) is answering
        announced = await notify_new_channel_chat_once(db, session_record, conversation)
        # The team already hears about this message as a new or waiting chat
        team_paged = announced or is_new_session
        if not agent_uses_ai:
            team_paged = await notify_team_chat_waits(db, session_record, announced=False,
                                                     paged_as_new=announced) or team_paged

        # Human is handling (or a transfer the AI doesn't fill is pending, or this
        # agent never uses AI): store + relay to the agent dashboard, never run the bot.
        if (session_record.user_id is not None
                or (session_record.status == SessionStatus.TRANSFERRED and not ai_fills_the_wait)
                or not ai_replies_enabled):
            stored = _store_customer_message(db, inbound, session_record, agent_id,
                                             customer_id, org_id, account)
            await relay_stored_message(session_record, stored, USER_MESSAGE)
            await announce_inbound(account, session_record, customer_id, inbound,
                                   HandledBy.HUMAN, received_at)

            # Nothing will answer this on its own, so acknowledge once — on a
            # channel an unanswered message reads as a dead number. An Offline
            # agent says so, once per conversation, even one already under way;
            # otherwise only on the opening message of a brand-new conversation.
            if should_tell_offline(agent, session_record):
                await tell_customer_agent_offline(db, session_record, agent)
            elif is_new_session and not agent_uses_ai:
                await notify_customer(db, session_record, HUMAN_ONLY_ACK,
                                      channels_only=False)
            elif agent_uses_ai and not plan_allows and session_record.user_id is None:
                await tell_customer_ai_is_off(db, session_record)
            if not team_paged:
                await notify_customer_message(db, session_record, stored)
            return

        await announce_inbound(account, session_record, customer_id, inbound,
                               HandledBy.AI, received_at)

        if ai_config is None:
            logger.error(f"No AI config for org {org_id}; dropping {account.channel_type} message")
            return

        # Show a typing indicator while the agent composes its reply
        if adapter is not None:
            await adapter.send_typing(account, conversation)

        turn = await _run_chat_agent(
            db, account, ai_config, inbound,
            org_id=org_id, agent_id=str(agent_id),
            customer_id=customer_id, session_id=session_id,
            conversation=conversation,
            choice_limits=choice_limits,
        )
        if ai_fills_the_wait and not team_paged:
            await notify_customer_message(db, session_record,
                                          ChatRepository(db).get_message(turn.user_message_id))
        response, bot_message_id, media = turn.response, turn.bot_message_id, turn.media
        # The team may have taken the chat, or answered from the channel's own
        # app, while the reply was being written
        team_answers = ai_pause.is_paused_now(db, session_id) or person_has_it_now(db, session_id)
        if response is None:
            # The agent hard-failed. Still send a reply so a typing indicator /
            # placeholder (Slack, LINE) resolves instead of dangling.
            if team_answers:
                return
            await _deliver(db, session_record, {
                'message': "Sorry, I hit an error handling that — please try again.",
                'type': 'chat_response',
            }, source=MessageSource.SYSTEM)
            return

        record_lead_from_response(
            db, response,
            organization_id=account.organization_id,
            agent_id=agent_id,
            customer_id=customer_id,
            session_id=session_id,
            channel=account.channel_type,
            # The platform vouches for who is messaging.
            scope=VERIFIED_SCOPE,
        )

        if team_answers:
            _drop_draft(db, conversation, bot_message_id, response.message)
            return

        delivery = await _deliver(db, session_record, {
            'message': response.message,
            'type': 'chat_response',
            'transfer_to_human': getattr(response, 'transfer_to_human', False),
            'end_chat': getattr(response, 'end_chat', False),
            **({MEDIA_KEY: media} if media else {}),
        }, source=MessageSource.AI, message_id=bot_message_id,
            interactive=_offered_choices(response, choice_limits))
        if not delivery.ok and bot_message_id is not None:
            await report_delivery_failure(db, bot_message_id, delivery)

        await _send_channel_prompts(db, adapter, account, conversation, response)
    except Exception as e:
        logger.error(f"Error processing channel message: {e}", exc_info=True)
    finally:
        close_session(db)


def _drop_draft(db: Session, conversation, message_id: Optional[int], text: str) -> None:
    """The AI's reply won't be sent: the inbox must not show it, nor the plan
    count it, but the AI remembers writing it, so it is told it wasn't sent."""
    logger.info(f"Dropping the AI's reply in session {conversation.session_id}: the team answered meanwhile")
    if message_id is not None:
        ChatRepository(db).delete_message(message_id)
    remember_unsent_reply(db, conversation, text)


async def _send_channel_prompts(db, adapter, account, conversation, response) -> None:
    """After the reply, surface channel-native prompts. Rating is deliberately
    NOT asked on external channels — it is a web-widget-only feature; here we
    only request a phone number when the agent asks for contact."""
    if adapter is None:
        return
    try:
        if getattr(response, 'request_contact', False):
            await adapter.request_phone(
                account, conversation,
                "To help us follow up, tap below to share your phone number.")
    except Exception as e:
        logger.error(f"Failed sending channel prompt: {e}")


@channel_task
async def process_channel_interaction(account_id, interaction: ChannelInteraction) -> None:
    """Handle a non-message interaction (a shared phone number) from a channel.
    Runs from a BackgroundTask with its own DB session."""
    db = await session_off_loop()
    try:
        account = ChannelAccountRepository(db).get_by_id(account_id)
        if account is None or not account.is_active:
            return
        conversation = ChannelConversationRepository(db).get_latest(
            account.id, external_ids(account.channel_type, interaction.external_conversation_id))
        if conversation is None:
            return

        if interaction.type == "contact":
            _handle_contact(db, conversation, interaction)
    except Exception as e:
        logger.error(f"Error processing channel interaction: {e}", exc_info=True)
    finally:
        close_session(db)


def _handle_contact(db, conversation, interaction: ChannelInteraction) -> None:
    """Store a shared phone number on the customer record."""
    if not interaction.phone or conversation.customer_id is None:
        return
    from app.models.customer import Customer
    customer = db.query(Customer).filter(Customer.id == conversation.customer_id).first()
    if customer is None:
        return
    meta = dict(customer.meta_data or {})
    meta["phone"] = interaction.phone
    customer.meta_data = meta
    # Also promote to the identity column (set-if-absent, conflict-guarded) so
    # the person becomes phone-addressable; meta_data keeps the raw value for
    # anything already reading it there. msisdn-lenient because the number is
    # platform-relayed (Telegram sends it with or without '+'), and one commit
    # for both writes — separate transactions left a crash window where the
    # two stores disagreed.
    phone = normalize_msisdn(interaction.phone)
    if phone:
        CustomerRepository(db).set_phone_if_absent(customer, phone)
    db.commit()
    logger.info(f"Stored shared phone for customer {conversation.customer_id}")


def _get_or_create_customer(db: Session, account: ChannelAccount,
                            inbound: InboundMessage, org_id: str) -> str:
    """Resolve the platform user to a Customer.

    When the channel already gives us the customer's real email (e.g. the
    email channel), use it verbatim so the same person is unified across
    channels and the widget. Otherwise synthesize a stable per-channel address.

    Phone is the second identity key: adapters that truthfully know the
    customer's number (WhatsApp, SMS) declare it in profile['phone'], and the
    repository resolves by phone before email — which is what unifies one human
    across phone-bearing channels and outbound sends.
    """
    real_email = (inbound.profile or {}).get('email')
    real_name = (inbound.profile or {}).get('name')
    if real_email and '@' in real_email:
        channel_email = real_email.lower()
    else:
        channel_email = f"{inbound.external_user_id}@{account.channel_type}.channel"
    customer = CustomerRepository(db).get_or_create_customer(
        email=channel_email,
        organization_id=uuid.UUID(org_id),
        full_name=real_name or placeholder_name(account.channel_type,
                                                inbound.external_user_id),
        # msisdn-lenient: adapters supply platform ids (wa_id, SMS sender),
        # which are E.164-without-plus — trusted in a way typed digits aren't.
        phone=normalize_msisdn((inbound.profile or {}).get('phone')),
    )
    # Upgrade an existing placeholder name once we've resolved the real one
    # (get_or_create doesn't update an existing customer's name).
    if real_name and is_placeholder_name(customer.full_name, account.channel_type):
        try:
            customer.full_name = real_name
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to update customer name: {e}")
    return str(customer.id)


async def _enrich_customer_name(db: Session, adapter, account: ChannelAccount,
                                inbound: InboundMessage, customer_id: str) -> None:
    """Resolve the customer's real name via the platform API, but only while
    the stored name is still a placeholder.

    Channels like Slack send just a user id in the webhook, so we look the name
    up via e.g. users.info. Gating on the placeholder means we make that network
    call once — for a new/unresolved customer — not on every inbound message.
    """
    customer = CustomerRepository(db).get_by_id(uuid.UUID(customer_id))
    if customer is None or not is_placeholder_name(customer.full_name, account.channel_type):
        return
    try:
        enrichment = await adapter.fetch_profile(account, inbound.external_user_id)
    except Exception as e:
        logger.debug(f"Profile enrichment failed (non-critical): {e}")
        return
    name = (enrichment or {}).get('name')
    if not name:
        return
    try:
        customer.full_name = name
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update customer name: {e}")


def _agent_changed(session_record, agent_id) -> bool:
    """Whether this channel now answers with a different agent than the one the
    open session was started with.

    A session is bound to one agent: its stored history, and the AI runtime's
    own memory for that session id, belong to that agent. Carrying it over to a
    newly configured agent makes the new agent answer out of the previous one's
    retrieved knowledge, and splits the inbox list in two — the conversations
    query groups by agent *and* session, while the detail view keys on session
    alone, so the same thread appears twice and neither row opens the other.

    A missing session likewise needs a new one. A human-handled or
    transferred chat is left alone: rotating it would drop the agent out of a
    live conversation mid-reply.
    """
    if session_record is None:
        return True
    if session_record.user_id is not None:
        return False
    if session_record.status == SessionStatus.TRANSFERRED:
        return False
    return str(session_record.agent_id) != str(agent_id)


def _id_or_none(value) -> Optional[str]:
    """An id as a string, keeping None as None (str(None) is "None")."""
    return str(value) if value is not None else None


def _get_or_create_session(db: Session, account: ChannelAccount, inbound: InboundMessage,
                           agent_id, customer_id: str, org_id: str):
    """Find the open session for this platform conversation or start a new one.

    Returns (session, conversation, is_new) — callers use is_new to notify the
    team only when a conversation actually starts.
    """
    conv_repo = ChannelConversationRepository(db)
    session_repo = SessionToAgentRepository(db)

    conversation = conv_repo.get_active_any(account.id, external_ids(account.channel_type, inbound.external_conversation_id))
    if conversation is not None:
        session_record = session_repo.get_session(conversation.session_id)
        if not _agent_changed(session_record, agent_id):
            conv_repo.touch_inbound(conversation)
            return session_record, conversation, False
        # Retire the thread so the newly configured agent starts clean. Closing
        # the session is what makes get_active skip it, so the create below
        # opens a fresh conversation for the same platform thread.
        logger.info(
            f"Agent changed for {account.channel_type} account {account.id}; "
            f"starting a new session for conversation {inbound.external_conversation_id}")
        session_repo.close_session(conversation.session_id)

    session_id = str(uuid.uuid4())
    adapter = get_adapter(account.channel_type)
    session_record = session_repo.create_session(
        session_id=session_id,
        agent_id=_id_or_none(agent_id),
        customer_id=customer_id,
        organization_id=org_id,
        channel=account.channel_type,
        title=adapter.conversation_title(inbound) if adapter is not None else None,
    )
    conversation = conv_repo.create(
        channel_account_id=account.id,
        channel_type=account.channel_type,
        external_conversation_id=inbound.external_conversation_id,
        external_user_id=inbound.external_user_id,
        session_id=uuid.UUID(session_id),
        organization_id=account.organization_id,
        agent_id=agent_id,
        customer_id=uuid.UUID(customer_id),
        extra=team_not_yet_notified(),
    )
    return session_record, conversation, True


async def _keep_app_handled(db: Session, adapter, account: ChannelAccount, session_record,
                            inbound: InboundMessage, agent_id, customer_id, org_id, received_at) -> None:
    """A message an installed app (or a code the business answers) took: kept
    in the conversation and on the dashboard, marked read, and announced as
    the app's, with no AI reply."""
    stored = _store_customer_message(db, inbound, session_record, agent_id,
                                     customer_id, org_id, account, created_at=received_at)
    await relay_stored_message(session_record, stored, USER_MESSAGE)
    if adapter is not None:
        await adapter.mark_read(account, inbound.external_message_id)
    await announce_inbound(account, session_record, customer_id, inbound, HandledBy.APP, received_at)


def _requester_reopens(db: Session, account: ChannelAccount, inbound: InboundMessage) -> bool:
    """A reply in a thread whose chat was closed reopens it only when the
    person who mentioned the bot wrote it: a colleague's "thanks" afterwards
    stays in Slack."""
    latest = ChannelConversationRepository(db).get_latest(account.id, inbound.external_conversation_id)
    return latest is not None and latest.external_user_id == inbound.external_user_id


async def _record_thread_participant(db: Session, adapter, account: ChannelAccount, conversation,
                                     inbound: InboundMessage) -> None:
    """Someone else's reply in a thread the bot follows for another person:
    kept in that conversation (the inbox, and thread_context for the AI's
    next turn), but not answered. It makes no customer of them, skips the
    business's own replies (codes, keywords, apps), and pages no one: whoever
    holds the chat hears of it like any message in it."""
    session_record = SessionToAgentRepository(db).get_session(conversation.session_id)
    if session_record is None:
        return
    received_at = datetime.now(timezone.utc)
    release_connection(db)
    if adapter is not None:
        inbound = await adapter.expand_inbound(account, inbound)
    author = await _thread_author(adapter, account, inbound)
    inbound = replace(inbound, thread_author=author)
    stored = _store_customer_message(db, inbound, session_record, session_record.agent_id,
                                     _id_or_none(session_record.customer_id), str(account.organization_id),
                                     account, created_at=received_at)
    if stored is None:
        return
    await relay_stored_message(session_record, stored, USER_MESSAGE)
    await notify_customer_message(db, session_record, stored)


async def _catch_up_thread(db: Session, adapter, account: ChannelAccount, session_record,
                           inbound: InboundMessage) -> None:
    """The bot was just brought into a thread already under way: keep what
    was said before it (the inbox shows it in place; thread_context gives it
    to the AI), each message under its author and at the time it was said."""
    for earlier in await adapter.catch_up(account, inbound):
        earlier = await adapter.expand_inbound(account, earlier)
        earlier = replace(earlier, thread_author=await _thread_author(adapter, account, earlier))
        _store_customer_message(db, earlier, session_record, session_record.agent_id,
                                _id_or_none(session_record.customer_id), str(account.organization_id),
                                account, created_at=earlier.timestamp)


async def _thread_author(adapter, account: ChannelAccount, inbound: InboundMessage) -> dict:
    """Who wrote a message in someone else's conversation: id and name."""
    name = (inbound.profile or {}).get("name")
    if not name and adapter is not None:
        name = (await adapter.fetch_profile(account, inbound.external_user_id)).get("name")
    return {"id": inbound.external_user_id,
            "name": name or placeholder_name(account.channel_type, inbound.external_user_id)}


def _store_customer_message(db: Session, inbound: InboundMessage, session_record,
                            agent_id, customer_id: str, org_id: str,
                            account: ChannelAccount, created_at: Optional[datetime] = None,
                            unseen_by_ai: bool = False):
    """Persist a customer message on the paths the AI doesn't answer (the AI
    path persists inside ChatAgent.get_response). Returns the stored row for
    the relay."""
    message = {
        "message": reply_text(db, account.id, inbound, external_ids(account.channel_type, inbound.external_conversation_id)),
        "message_type": "user",
        "session_id": str(session_record.session_id),
        "organization_id": org_id,
        "agent_id": _id_or_none(agent_id),
        "customer_id": customer_id,
        "attributes": inbound_attributes(inbound, account.channel_type),
    }
    if created_at is not None:
        message["created_at"] = created_at
    if unseen_by_ai:
        message["attributes"][UNSEEN_BY_AI] = True
    return ChatRepository(db).create_message(message)


class AgentTurn(NamedTuple):
    """What the AI made of one customer message."""
    response: Optional[ChatResponse] = None  # None: the agent hard-failed
    bot_message_id: Optional[int] = None  # the stored reply
    media: Optional[list] = None  # the pictures and videos it shows
    user_message_id: Optional[int] = None  # the stored customer message


async def _run_chat_agent(db: Session, account: ChannelAccount, ai_config,
                          inbound: InboundMessage, org_id: str, agent_id: str,
                          customer_id: str, session_id: str, conversation=None,
                          choice_limits: Optional[InteractiveLimits] = None) -> AgentTurn:
    """Run the AI agent for one turn. Workflow-enabled agents fall back to the
    plain agent on external channels (workflow forms are widget-only)."""
    # Everything the model call needs, read before the connection is let go:
    # it isn't held through the call, and these rows would reload on access
    channel = account.channel_type
    message = reply_text(db, account.id, inbound, external_ids(account.channel_type, inbound.external_conversation_id))
    attributes = inbound_attributes(inbound, channel)
    memory = await customer_memory.channel_context(db, customer_memory.Conversation(
        organization_id=str(org_id), agent_id=str(agent_id), customer_id=str(customer_id),
        session_id=str(session_id), channel=channel))
    extra_context = "\n\n".join(
        p for p in (memory, business_message_context(conversation), thread_context(db, session_id),
                    missed_context(db, session_id, conversation)) if p) or None
    model = dict(
        api_key=decrypt_api_key(ai_config.encrypted_api_key),
        model_name=ai_config.model_name,
        model_type=ai_config.model_type.value if hasattr(ai_config.model_type, 'value') else ai_config.model_type,
        base_url=(ai_config.settings or {}).get('base_url'),
    )
    release_connection(db)
    chat_agent = await ChatAgent.create_async(
        **model,
        org_id=org_id,
        agent_id=agent_id,
        customer_id=customer_id,
        session_id=session_id,
        channel=channel,
        extra_context=extra_context,
        choice_limits=choice_limits,
    )
    try:
        response = await chat_agent.get_response(
            message=message,
            session_id=session_id,
            org_id=org_id,
            agent_id=agent_id,
            customer_id=customer_id,
            user_attributes=attributes,
        )
        return AgentTurn(response, chat_agent.last_bot_message_id, chat_agent.last_ui_extras.get(MEDIA_KEY),
                         chat_agent.last_user_message_id)
    except Exception as e:
        logger.error(f"Chat agent error on {channel} session {session_id}: {e}")
        return AgentTurn(user_message_id=chat_agent.last_user_message_id)
    finally:
        await chat_agent.safe_cleanup_mcp_tools()


def _offered_choices(response, limits: Optional[InteractiveLimits]) -> Optional[InteractiveMessage]:
    """The agent's choices as the interactive message to send with its reply."""
    options = getattr(response, 'quick_replies', None)
    return from_options(response.message, options, limits) if options and limits is not None else None


async def _deliver(db: Session, session_record, payload: dict, *, source: MessageSource,
                   message_id: Optional[int] = None,
                   interactive: Optional[InteractiveMessage] = None) -> DeliveryResult:
    """Deliver a reply and log any failure. Callers that have a stored
    message mark it (report_delivery_failure), which also tells open inboxes.
    """
    result = await deliver_to_customer(db, session_record, payload, message_id=message_id,
                                       interactive=interactive, source=source)
    if not result.ok:
        logger.warning(
            f"Undelivered reply on {getattr(session_record, 'channel', 'unknown')} "
            f"session {session_record.session_id}: {result.reason}")
    return result
