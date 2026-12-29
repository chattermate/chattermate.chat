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
from enum import Enum
from typing import Collection, Optional
from uuid import UUID

from sqlalchemy import String, and_, cast, false, not_, or_, select
from sqlalchemy.sql.elements import ColumnElement

from app.channels.constants import MessageSource
from app.models.agent import Agent
from app.models.chat_history import ChatHistory
from app.models.conversation_note import ConversationNote, ConversationNoteMention
from app.models.customer import Customer
from app.models.session_to_agent import SessionStatus, SessionToAgent

NEGATIVE_SENTIMENT = 'negative'


class InboxView(str, Enum):
    """The inbox's saved views. Each is one condition on a session (with its
    agent joined), shared by the list and its counts so a view's count is
    always the number of rows the view lists."""
    MINE = 'mine'
    MENTIONS = 'mentions'
    WAITING = 'waiting'
    OPEN = 'open'
    AI = 'ai'
    RESOLVED_BY_AI = 'resolved_by_ai'
    CLOSED = 'closed'
    NEGATIVE = 'negative'
    SNOOZED = 'snoozed'


class InboxSort(str, Enum):
    NEWEST = 'newest'
    WAITING_LONGEST = 'waiting_longest'


def not_closed() -> ColumnElement:
    return SessionToAgent.status != SessionStatus.CLOSED


def awake(now: datetime) -> ColumnElement:
    """Not snoozed, or its snooze is over. A customer's new message clears the
    snooze (ChatRepository.create_message), so a reply always shows."""
    return or_(SessionToAgent.snoozed_until.is_(None), SessionToAgent.snoozed_until <= now)


def snoozed(now: datetime) -> ColumnElement:
    return SessionToAgent.snoozed_until > now


def mentions(user_id: Optional[UUID]) -> ColumnElement:
    """A team note on the conversation mentions this user."""
    if not user_id:
        return false()
    return (
        select(ConversationNoteMention.note_id)
        .join(ConversationNote, ConversationNote.id == ConversationNoteMention.note_id)
        .where(ConversationNote.session_id == SessionToAgent.session_id, ConversationNoteMention.user_id == user_id)
        .exists()
    )


def ai_paused(now: datetime) -> ColumnElement:
    """The team is answering it outside ChatterMate (services/ai_pause.py)."""
    return SessionToAgent.ai_paused_until > now


def not_ai_paused(now: datetime) -> ColumnElement:
    return or_(SessionToAgent.ai_paused_until.is_(None), SessionToAgent.ai_paused_until <= now)


def customer_wrote_last() -> ColumnElement:
    last_type = select(ChatHistory.message_type).where(
        ChatHistory.session_id == SessionToAgent.session_id,
    ).order_by(ChatHistory.created_at.desc(), ChatHistory.id.desc()).limit(1).correlate(SessionToAgent)
    return last_type.scalar_subquery() == 'user'


def waiting_for_human(now: datetime) -> ColumnElement:
    """Nobody holds it and no AI reply is coming: handed over, queued for a
    group, the agent doesn't answer with AI (Offline or AI replies off), or
    there is no agent (the joined row is missing). Mirrors chatHandler() in
    the frontend's utils/chatState.ts. A chat the team answers outside
    ChatterMate waits only once the customer has written back."""
    return and_(
        SessionToAgent.user_id.is_(None),
        or_(
            and_(
                not_ai_paused(now),
                or_(
                    SessionToAgent.status == SessionStatus.TRANSFERRED,
                    SessionToAgent.group_id.isnot(None),
                    not_(Agent.answers_with_ai),
                    Agent.id.is_(None),
                ),
            ),
            and_(ai_paused(now), customer_wrote_last()),
        ),
    )


def ai_handling(now: datetime) -> ColumnElement:
    """The AI is answering: the exact complement of waiting_for_human among
    unheld chats where it isn't paused."""
    return and_(
        SessionToAgent.user_id.is_(None),
        not_ai_paused(now),
        SessionToAgent.status == SessionStatus.OPEN,
        SessionToAgent.group_id.is_(None),
        Agent.id.isnot(None),
        Agent.answers_with_ai,
    )


def answered_from_phone() -> ColumnElement:
    """The team answered it from the channel's own app: not the AI's work."""
    return select(ChatHistory.id).where(
        ChatHistory.session_id == SessionToAgent.session_id,
        ChatHistory.message_type == 'agent',
        ChatHistory.attributes['source'].as_string() == MessageSource.PHONE.value,
    ).correlate(SessionToAgent).exists()


def resolved_by_ai(since: datetime) -> ColumnElement:
    """Closed since `since` with no person ever involved: never handed over,
    not held at the end, and no teammate ever wrote to the customer (a chat
    taken over, answered, then handed back is the team's work, not the AI's).
    Sessions closed before closed_at existed have none and never match."""
    team_replied = select(ChatHistory.id).where(
        ChatHistory.session_id == SessionToAgent.session_id,
        ChatHistory.message_type == 'agent',
    ).correlate(SessionToAgent).exists()  # the list query also reads chat_history
    return and_(
        SessionToAgent.status == SessionStatus.CLOSED,
        SessionToAgent.closed_at >= since,
        SessionToAgent.user_id.is_(None),
        SessionToAgent.handed_over_at.is_(None),
        ~team_replied,
    )


def negative_sentiment() -> ColumnElement:
    return SessionToAgent.sentiment_label == NEGATIVE_SENTIMENT


def mine(current_user_id: Optional[UUID]) -> ColumnElement:
    return SessionToAgent.user_id == current_user_id if current_user_id else false()


def active(now: datetime) -> ColumnElement:
    """In the open views: not closed and not snoozed."""
    return and_(not_closed(), awake(now))


def view_clause(
    view: InboxView, current_user_id: Optional[UUID], today_start: datetime, now: datetime,
) -> ColumnElement:
    """The condition a session meets to be listed in `view`."""
    if view == InboxView.MINE:
        return and_(active(now), mine(current_user_id))
    if view == InboxView.MENTIONS:
        return and_(active(now), mentions(current_user_id))
    if view == InboxView.WAITING:
        return and_(active(now), waiting_for_human(now))
    if view == InboxView.OPEN:
        return active(now)
    if view == InboxView.AI:
        return and_(active(now), ai_handling(now))
    if view == InboxView.RESOLVED_BY_AI:
        return resolved_by_ai(today_start)
    if view == InboxView.CLOSED:
        return SessionToAgent.status == SessionStatus.CLOSED
    if view == InboxView.NEGATIVE:
        return and_(active(now), negative_sentiment())
    if view == InboxView.SNOOZED:
        return and_(not_closed(), snoozed(now))
    raise ValueError(f"Unknown inbox view: {view}")


def _like_pattern(term: str) -> str:
    """A substring pattern with the term's own LIKE wildcards taken literally."""
    escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


def search_clause(term: str, text_matches: Collection[UUID] = ()) -> ColumnElement:
    """Customer name, email, phone, external id, or a value the site passed about them
    (custom_data: an order number, an account id) containing `term`, or one of
    `text_matches`: conversations whose messages or title contain it.

    Messages and titles are encrypted at rest, so SQL cannot search them; the
    caller finds those in the app (ChatRepository.sessions_mentioning). The
    customer's contact fields and custom data are stored plain.
    """
    pattern = _like_pattern(term)
    clauses = [
        Customer.full_name.ilike(pattern, escape='\\'),
        Customer.email.ilike(pattern, escape='\\'),
        Customer.phone.ilike(pattern, escape='\\'),
        Customer.external_id.ilike(pattern, escape='\\'),
        cast(Customer.meta_data, String).ilike(pattern, escape='\\'),
    ]
    if text_matches:
        clauses.append(SessionToAgent.session_id.in_(list(text_matches)))
    return or_(*clauses)
