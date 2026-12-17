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

from typing import Optional

from sqlalchemy import Column, Integer, String, JSON, ForeignKey, TIMESTAMP, func, UUID, Interval, Float, Index, text
from sqlalchemy.orm import relationship
from app.core.encryption import EncryptedText
from app.database import Base

# The inbox's id for a reply it sends: a UUID, with room to spare
CLIENT_ID_MAX_LENGTH = 64


class ChatHistory(Base):
    __tablename__ = "chat_history"
    __table_args__ = (
        # Every read of a conversation filters by session_id and orders by
        # (created_at, id) — the inbox previews, get_session_history, the AI's
        # context window. Declared here as well as in the migration so autogenerate
        # never proposes dropping it and the sqlite test schema matches Postgres.
        Index('ix_chat_history_session_created', 'session_id',
              text('created_at DESC'), text('id DESC')),
        # Delivery receipts look their message up by platform id
        Index('ix_chat_history_org_external_message', 'organization_id', 'external_message_id',
              postgresql_where=text('external_message_id IS NOT NULL'),
              sqlite_where=text('external_message_id IS NOT NULL')),
        # A reply the inbox sends again (Retry) is stored once (agent_reply.py)
        Index('uq_chat_history_session_client_id', 'session_id', 'client_id', unique=True,
              postgresql_where=text('client_id IS NOT NULL'),
              sqlite_where=text('client_id IS NOT NULL')),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(UUID(as_uuid=True), ForeignKey(
        "organizations.id", ondelete="SET NULL"), nullable=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey(
        "users.id", ondelete="SET NULL"), nullable=True)
    customer_id = Column(UUID(as_uuid=True), ForeignKey(
        "customers.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_id = Column(UUID(as_uuid=True), ForeignKey(
        "agents.id", ondelete="SET NULL"), nullable=True)
    session_id = Column(UUID(as_uuid=True), ForeignKey("session_to_agents.session_id"), nullable=True)
    # Encrypted at rest — see app.core.encryption. Storage stays text, so rows
    # written before the change read back as plaintext until the backfill lands.
    message = Column(EncryptedText, nullable=False)
    # A person's reply they edited after sending: what it said first
    # (app/services/message_edits.py; attributes.edited_at says when)
    original_message = Column(EncryptedText, nullable=True)
    # 'user', 'bot', or 'agent'
    message_type = Column(String, nullable=False)
    attributes = Column(JSON, default={})
    sentiment_label = Column(String, nullable=True)  # 'positive', 'neutral', 'negative'
    sentiment_score = Column(Float, nullable=True)  # -1.0 to 1.0
    # Channel messages only: the platform's id for this message (WhatsApp wamid)
    # and its latest delivery receipt — app.channels.base.DeliveryState values.
    external_message_id = Column(String, nullable=True)
    channel_status = Column(String(16), nullable=True)
    channel_status_at = Column(TIMESTAMP(timezone=True), nullable=True)
    # The inbox's own id for a reply it sent (a UUID), so sending it again
    # stores nothing twice
    client_id = Column(String(CLIENT_ID_MAX_LENGTH), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(),
                        onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="chat_histories")
    customer = relationship("Customer", back_populates="chat_histories")
    agent = relationship("Agent", back_populates="chat_histories")
    organization = relationship("Organization", back_populates="chat_histories")
    session_assignment = relationship("SessionToAgent")


# attributes key on a message from a shared thread that wasn't said to the agent
# by the conversation's customer (a Slack thread the bot was brought into): a
# colleague's reply, or what the thread said before the bot joined. {"id",
# "name"}: the name is the writer's platform display name, kept beside the row
# as the customer's own name is kept on the customer, so the inbox can say who
# wrote it.
THREAD_AUTHOR = "thread_author"
# attributes flag on such a message said before the bot joined (read back
# then); its writer may be the customer too
THREAD_HISTORY = "thread_history"
# How a transcript names their writer: never "Customer"
EARLIER_IN_THREAD = "Earlier in the thread"
OTHER_IN_THREAD = "Someone else in the thread"


def from_the_thread(attributes) -> bool:
    """Whether a message's attributes say it came from the thread rather than
    the customer talking to the agent."""
    return isinstance(attributes, dict) and isinstance(attributes.get(THREAD_AUTHOR), dict)


def not_from_the_thread():
    """Filter for the messages that didn't (the customer's own, and every other kind)."""
    return ChatHistory.attributes[THREAD_AUTHOR].as_string().is_(None)


def thread_speaker(attributes) -> Optional[str]:
    """How a transcript names a thread message's writer; None for the conversation's own."""
    if not from_the_thread(attributes):
        return None
    return EARLIER_IN_THREAD if attributes.get(THREAD_HISTORY) else OTHER_IN_THREAD
