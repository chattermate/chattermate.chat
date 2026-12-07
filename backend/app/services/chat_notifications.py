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

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.session_to_agent import SessionStatus
from app.repositories.channels import ChannelConversationRepository
from app.repositories.chat import ChatRepository
from app.repositories.group import GroupRepository
from app.repositories.notification_settings import UserNotificationSettingsRepository
from app.repositories.user import UserRepository
from app.utils.uuids import as_uuid
from app.services.notifications import ChatNotificationEvent, notify_chat_event

logger = get_logger(__name__)

# A brand-new chat belongs to nobody, so recipients are whoever could actually
# open it from the inbox. Anything narrower (e.g. the agent's groups) misses
# new chats, which usually have no group at all.
UNASSIGNED_CHAT_VIEWERS = (
    "view_all_chats",
    "manage_all_chats",
    "view_unassigned_chats",
    "super_admin",
)

# The team's notice for a chat that waits for a human (transfer or no AI)
WAITING_CHAT_TITLE = "Chat waiting for a human"

CHANNEL_LABELS = {
    "web": "the web widget",
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "messenger": "Messenger",
    "instagram": "Instagram",
    "email": "email",
}


async def notify_new_chat(db: Session, session) -> None:
    """Tell the team a customer started a new conversation.

    Never raises — chat creation must not fail because a push did.
    """
    try:
        if session is None or not session.organization_id:
            return

        users = UserRepository(db).get_users_with_any_permission(
            session.organization_id, UNASSIGNED_CHAT_VIEWERS
        )
        if not users:
            return

        channel = CHANNEL_LABELS.get(session.channel, session.channel or "chat")
        await notify_chat_event(
            db=db,
            user_ids=[user.id for user in users],
            event=ChatNotificationEvent.NEW_CHAT,
            title="New chat",
            message=f"A new conversation started on {channel}.",
            metadata={"session_id": str(session.session_id)},
        )
    except Exception as e:
        logger.error(f"Error notifying new chat: {e}")


# channel_conversations.extra flag. A thread is created with it False and it
# turns True once the team has been told. A thread with no flag at all predates
# it and was announced when it was created, so it is never announced again.
TEAM_NOTIFIED = "team_notified"


def team_not_yet_notified() -> dict:
    """The extra a new channel thread starts with."""
    return {TEAM_NOTIFIED: False}


async def notify_new_channel_chat_once(db: Session, session, conversation) -> bool:
    """notify_new_chat for a channel thread, at most once. A thread can start
    without needing the team — an external app answered it, or the business
    sent the first message — so the moment to tell them is the first time it
    actually reaches the AI or the inbox, not when it was created.

    The flag is claimed under the conversation's row lock, so two first
    messages processed at once page the team once. A thread a human already
    holds is marked without paging anyone. Returns whether the team was
    paged."""
    if conversation is None or (conversation.extra or {}).get(TEAM_NOTIFIED) is not False:
        return False
    previous = ChannelConversationRepository(db).merge_extra(conversation, {TEAM_NOTIFIED: True})
    if (previous or {}).get(TEAM_NOTIFIED) is not False:
        return False  # another process claimed it first
    if getattr(session, 'user_id', None) is not None:
        return False
    await notify_new_chat(db, session)
    return True


async def notify_team_chat_waits(db: Session, session, announced: bool, paged_as_new: bool = False) -> bool:
    """An open chat nobody holds, whose agent doesn't answer with AI (Offline,
    AI replies off, or no agent): it is the team's now. Stamps when it was
    handed to them, which starts its wait and keeps it out of "resolved by
    AI", and pages them once, like a transfer (on by default; the opt-in
    new-chat notice alone left a human-only inbox silent). The stamp is the
    "told" mark: a chat switched Offline mid-conversation pages on its next
    message, not on every one. `announced` is True when the team hears about
    this message another way (a reopened chat). `paged_as_new`: the same
    message just paged it as a new chat, so whoever got that isn't told twice.
    Returns whether this message handed the chat to the team just now.

    Never raises — the customer's message must still be stored."""
    try:
        if (session is None or session.user_id is not None or session.handed_over_at is not None
                or session.status != SessionStatus.OPEN):
            return False
        session.handed_over_at = datetime.now(timezone.utc)
        db.commit()
        if not announced:
            recipients = set(waiting_chat_recipients(db, session, session.group_id))
            if paged_as_new:
                recipients -= UserNotificationSettingsRepository(db).filter_enabled(
                    recipients, ChatNotificationEvent.NEW_CHAT.value)
            await notify_chat_event(
                db=db,
                user_ids=recipients,
                event=ChatNotificationEvent.CHAT_TRANSFER,
                title=WAITING_CHAT_TITLE,
                message="A chat is waiting for someone to take it over.",
                metadata={"session_id": str(session.session_id)},
            )
        return True
    except Exception as e:
        logger.error(f"Error telling the team a chat waits: {e}")
        return False


async def notify_chat_assigned(db: Session, session, user_id, assigned_by: Optional[str] = None) -> None:
    """Tell a user a colleague handed them a conversation.

    Never raises, and no-ops when someone claims a chat for themselves.
    """
    try:
        if not user_id or (assigned_by and str(assigned_by) == str(user_id)):
            return

        await notify_chat_event(
            db=db,
            user_ids=[user_id],
            event=ChatNotificationEvent.CHAT_ASSIGNED,
            title="Chat assigned to you",
            message="A conversation has been assigned to you.",
            metadata={"session_id": str(session.session_id)},
        )
    except Exception as e:
        logger.error(f"Error notifying chat assignment: {e}")


def waiting_chat_recipients(db: Session, session, group_id) -> list:
    """Who to tell about a chat that waits for a human.

    A group queue notifies that group; without one the chat belongs to nobody,
    so it goes to whoever could actually open it from the inbox.
    """
    if group_id:
        group = GroupRepository(db).get_group_with_users(as_uuid(group_id))
        users = group.users if group else []
    else:
        users = UserRepository(db).get_users_with_any_permission(
            session.organization_id, UNASSIGNED_CHAT_VIEWERS
        )
    return [user.id for user in users]


# Customer messages closer together than this are one burst: the team hears
# about the first, not every line of it.
MESSAGE_BURST_WINDOW = timedelta(minutes=5)


def _utc(moment: datetime) -> datetime:
    """A stored timestamp as aware UTC (naive ones are UTC already)."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# What breaks a burst: a person answering. The AI's holding replies to a chat
# waiting for a human don't, or each line would page the group again.
CONVERSATION_TURNS = ('user', 'agent')


def _continues_burst(db: Session, message) -> bool:
    """Whether `message` follows the customer's own message from moments ago,
    with no one from the team answering in between: already announced."""
    previous = ChatRepository(db).message_before(message.session_id, message.id, CONVERSATION_TURNS)
    if previous is None or previous.message_type != 'user' or previous.created_at is None:
        return False
    sent_at = _utc(message.created_at) if message.created_at else datetime.now(timezone.utc)
    return sent_at - _utc(previous.created_at) < MESSAGE_BURST_WINDOW


def _message_recipients(db: Session, session) -> list:
    """Who a customer's message is for: the person holding the chat, or, while
    it waits for a human, the group (or everyone who can see unassigned chats).
    Nobody while the AI is answering it."""
    if session.user_id is not None:
        return [session.user_id]
    if session.status == SessionStatus.TRANSFERRED or session.handed_over_at is not None:
        return waiting_chat_recipients(db, session, session.group_id)
    return []


def _customer_name(session) -> str:
    customer = getattr(session, 'customer', None)
    return (getattr(customer, 'full_name', None) or '').strip() or 'The customer'


async def notify_customer_message(db: Session, session, message, reopened: bool = False) -> None:
    """Tell the team a customer wrote in a chat that is theirs to answer: one
    a human holds, or one waiting for a human. A reply that comes hours later
    otherwise lands silently in the inbox. `reopened`: this message reopened
    a closed chat, which is always worth saying.

    A burst of lines is announced once (MESSAGE_BURST_WINDOW). Never raises:
    the customer's message is already stored."""
    try:
        if session is None or message is None:
            return
        if not reopened and _continues_burst(db, message):
            return
        recipients = _message_recipients(db, session)
        if not recipients:
            return

        name = _customer_name(session)
        if reopened:
            title, text = "Chat reopened", f"{name} reopened a closed conversation."
        else:
            title, text = "New message", f"{name} sent a new message."
        await notify_chat_event(
            db=db,
            user_ids=recipients,
            event=ChatNotificationEvent.NEW_MESSAGE,
            title=title,
            message=text,
            metadata={"session_id": str(session.session_id)},
        )
    except Exception as e:
        logger.error(f"Error notifying a customer message: {e}")
