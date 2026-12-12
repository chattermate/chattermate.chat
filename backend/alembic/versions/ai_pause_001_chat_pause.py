"""The AI's pause in a conversation, and imported conversations

- session_to_agents.ai_paused_until: the AI stays quiet in this conversation
  until then, because the team is answering it outside ChatterMate.
- session_to_agents.imported_at: when the conversation was brought in from
  elsewhere; it didn't happen here, so reports leave it out.

Revision ID: ai_pause_001
Revises: fcm_token_phone_001
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# Keep revision ids under 32 characters: alembic_version.version_num is varchar(32).
revision: str = 'ai_pause_001'
down_revision: Union[str, None] = 'fcm_token_phone_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # session_to_agents is written on every message: give up rather than queue them
    # all behind this ALTER if a long transaction holds the table (re-run the deploy)
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('session_to_agents', sa.Column('ai_paused_until', sa.DateTime(timezone=True), nullable=True))
    op.add_column('session_to_agents', sa.Column('imported_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('session_to_agents', 'imported_at')
    op.drop_column('session_to_agents', 'ai_paused_until')
