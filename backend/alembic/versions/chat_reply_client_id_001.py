"""The inbox's own id on a reply it sent: one row per id per conversation

The inbox gives each reply an id (a UUID) before sending it. When it doesn't
hear back it offers Retry, which sends the same id again; the unique index
makes a reply that did arrive the first time stay one row, so the customer
gets it once.

Revision ID: chat_reply_client_id_001
Revises: chat_export_001
Create Date: 2026-12-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
# Keep revision ids under 32 characters: alembic_version.version_num is
# varchar(32).
revision: str = 'chat_reply_client_id_001'
down_revision: Union[str, None] = 'chat_export_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = 'uq_chat_history_session_client_id'


def upgrade() -> None:
    # if_not_exists throughout: the column commits before the index builds
    # (CONCURRENTLY can't share its transaction), so a start that dies
    # mid-build must be able to run this again.
    op.add_column('chat_history', sa.Column('client_id', sa.String(64), nullable=True),
                  if_not_exists=True)
    # Partial: only the inbox's replies carry one. Every row is NULL when it
    # builds, so it's quick; CONCURRENTLY keeps chat_history taking writes
    # while it does — migrations run on backend start. A build that fails
    # part-way leaves an INVALID index that IF NOT EXISTS would then skip: if
    # that happens, DROP INDEX uq_chat_history_session_client_id and restart.
    with op.get_context().autocommit_block():
        op.create_index(
            INDEX_NAME, 'chat_history', ['session_id', 'client_id'],
            unique=True,
            postgresql_where=sa.text('client_id IS NOT NULL'),
            postgresql_concurrently=True,
            if_not_exists=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(INDEX_NAME, table_name='chat_history',
                      postgresql_concurrently=True, if_exists=True)
    op.drop_column('chat_history', 'client_id', if_exists=True)
