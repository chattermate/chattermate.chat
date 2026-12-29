"""Know a signed-in customer by their id in the business's own system

POST /generate-token can name a person by `external_id`, so people without an
email address are the same customer each time they sign in. Unique per
organization, and only where set.

Built CONCURRENTLY so the table keeps taking writes while the backend starts;
see org_lookup_indexes_001 for why an invalid index is dropped first.

Revision ID: customer_external_id_001
Revises: run_previous_status_001
Create Date: 2026-12-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# Keep revision ids under 32 characters: alembic_version.version_num is varchar(32).
revision: str = 'customer_external_id_001'
down_revision: Union[str, None] = 'run_previous_status_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'customers'
COLUMN = 'external_id'
INDEX = 'uix_customer_external_id_org'


def _is_invalid(name: str) -> bool:
    return bool(op.get_bind().execute(
        sa.text("SELECT NOT indisvalid FROM pg_index WHERE indexrelid = to_regclass(:name)"),
        {'name': name},
    ).scalar())


def upgrade() -> None:
    # Kept when the index build below fails, so a second try must not trip over it
    op.add_column(TABLE, sa.Column(COLUMN, sa.String(255), nullable=True), if_not_exists=True)
    with op.get_context().autocommit_block():
        if _is_invalid(INDEX):
            op.drop_index(INDEX, table_name=TABLE, postgresql_concurrently=True, if_exists=True)
        op.create_index(INDEX, TABLE, ['organization_id', COLUMN], unique=True, postgresql_concurrently=True,
                        if_not_exists=True, postgresql_where=sa.text(f'{COLUMN} IS NOT NULL'))


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(INDEX, table_name=TABLE, postgresql_concurrently=True, if_exists=True)
    op.drop_column(TABLE, COLUMN)
