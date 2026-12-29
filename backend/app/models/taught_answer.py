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

An answer the business taught one AI agent: when a visitor asks this, say that.
"""

import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.encryption import EncryptedText
from app.database import Base


class TaughtAnswer(Base):
    """Its own table, not a help center article: an article is public, shared by
    every agent and stored readable, while this may start as a customer's words."""
    __tablename__ = 'taught_answers'
    __table_args__ = (
        # An agent's answers in the order they were taught, on every AI reply
        Index('ix_taught_answers_agent_created', 'agent_id', 'created_at', 'id'),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID(as_uuid=True), ForeignKey('organizations.id', ondelete='CASCADE'),
                             nullable=False, index=True)
    agent_id = Column(UUID(as_uuid=True), ForeignKey('agents.id', ondelete='CASCADE'), nullable=False)
    # Both may come from a chat: encrypted at rest like the messages
    question = Column(EncryptedText, nullable=False)
    answer = Column(EncryptedText, nullable=False)
    # Off: kept, but the AI doesn't use it
    enabled = Column(Boolean, nullable=False, default=True, server_default='true')
    # Goes up with every change, so two people editing at once can't overwrite each other
    version = Column(Integer, nullable=False, default=1, server_default='1')
    # Kept when they leave, so the answer stays
    updated_by = Column(UUID(as_uuid=True), ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
