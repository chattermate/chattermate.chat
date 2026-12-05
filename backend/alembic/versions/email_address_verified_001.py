"""An email address belongs to an organization once it is proven

Typing an address used to claim it for good: whoever connected
support@acme.com first blocked Acme itself. channel_accounts.address_verified
marks a proven row; only proven rows are unique per external account. Every
existing row is proven (the default), so nothing changes owner. An
organization still holds a given account once.

Revision ID: email_address_verified_001
Revises: notify_new_message_001
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'email_address_verified_001'
down_revision: Union[str, None] = 'notify_new_message_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'channel_accounts'
OLD_CONSTRAINT = 'uq_channel_account_external'
VERIFIED_INDEX = 'uq_channel_account_external_verified'
ORG_CONSTRAINT = 'uq_channel_account_org_external'


def upgrade() -> None:
    op.add_column(TABLE, sa.Column('address_verified', sa.Boolean(), nullable=False,
                                   server_default=sa.text('true')))
    op.create_index(VERIFIED_INDEX, TABLE, ['channel_type', 'external_account_id'], unique=True,
                    postgresql_where=sa.text('address_verified'))
    op.create_unique_constraint(ORG_CONSTRAINT, TABLE,
                                ['organization_id', 'channel_type', 'external_account_id'])
    op.drop_constraint(OLD_CONSTRAINT, TABLE, type_='unique')


def downgrade() -> None:
    # Two organizations may now hold the same unproven address; the old
    # constraint can't come back until one of them goes
    duplicates = op.get_bind().execute(sa.text(
        f"SELECT 1 FROM {TABLE} GROUP BY channel_type, external_account_id HAVING count(*) > 1 LIMIT 1"
    )).first()
    if duplicates:
        raise RuntimeError("Several organizations hold the same unproven email address; "
                           "remove the duplicates before downgrading")
    op.create_unique_constraint(OLD_CONSTRAINT, TABLE, ['channel_type', 'external_account_id'])
    op.drop_constraint(ORG_CONSTRAINT, TABLE, type_='unique')
    op.drop_index(VERIFIED_INDEX, table_name=TABLE)
    op.drop_column(TABLE, 'address_verified')
