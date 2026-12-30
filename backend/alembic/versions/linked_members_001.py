"""users.linked_user_id and auth_sessions.parent_session_id: linked member seats

Revision ID: linked_members_001
Revises: customer_external_id_001
Create Date: 2026-12-30

A linked member row is a seat in another workspace (a test workspace) for an
existing account: no email, no password, reached only by switching from that
account, in a session tied to the one it was switched from.

Both columns are nullable and NULL on every existing row, so nothing is
backfilled, and the CHECK holds on every existing row. The partial indexes
are built CONCURRENTLY (outside the transaction, hence the autocommit
blocks); a build that fails part-way leaves an INVALID
index that IF NOT EXISTS would then skip: if that happens, drop it and rerun.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'linked_members_001'
down_revision: Union[str, None] = 'customer_external_id_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USERS_INDEX = 'ix_users_linked_user_id'
SESSIONS_INDEX = 'ix_auth_sessions_parent_session_id'
CHECK_NAME = 'ck_users_linked_no_sign_in'


def upgrade() -> None:
    op.add_column('users', sa.Column('linked_user_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'fk_users_linked_user_id', 'users', 'users',
        ['linked_user_id'], ['id'], ondelete='CASCADE',
    )
    op.create_check_constraint(
        CHECK_NAME, 'users',
        'linked_user_id IS NULL OR (email IS NULL AND hashed_password IS NULL)',
    )

    op.add_column('auth_sessions', sa.Column('parent_session_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'fk_auth_sessions_parent_session_id', 'auth_sessions', 'auth_sessions',
        ['parent_session_id'], ['id'], ondelete='CASCADE',
    )

    with op.get_context().autocommit_block():
        op.create_index(
            USERS_INDEX, 'users', ['linked_user_id'], unique=True,
            postgresql_where=sa.text('linked_user_id IS NOT NULL'),
            postgresql_concurrently=True,
            if_not_exists=True,
        )
        op.create_index(
            SESSIONS_INDEX, 'auth_sessions', ['parent_session_id'],
            postgresql_where=sa.text('parent_session_id IS NOT NULL'),
            postgresql_concurrently=True,
            if_not_exists=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(SESSIONS_INDEX, table_name='auth_sessions',
                      postgresql_concurrently=True, if_exists=True)
        op.drop_index(USERS_INDEX, table_name='users',
                      postgresql_concurrently=True, if_exists=True)
    op.drop_constraint('fk_auth_sessions_parent_session_id', 'auth_sessions', type_='foreignkey')
    op.drop_column('auth_sessions', 'parent_session_id')
    op.drop_constraint(CHECK_NAME, 'users', type_='check')
    op.drop_constraint('fk_users_linked_user_id', 'users', type_='foreignkey')
    op.drop_column('users', 'linked_user_id')
