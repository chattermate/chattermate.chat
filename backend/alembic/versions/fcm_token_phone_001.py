"""fcm_tokens.is_phone + last_registered_at: push that reaches a phone

A phone locks and its dashboard stops sending heartbeats, yet push still
reaches it. Marking a phone's token, and when the app last registered it,
lets routing keep a teammate who is online and was on their phone recently.
Existing tokens are unmarked; each phone marks its own on the next app open.

Revision ID: fcm_token_phone_001
Revises: email_address_verified_001
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'fcm_token_phone_001'
down_revision: Union[str, None] = 'email_address_verified_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('fcm_tokens', sa.Column('is_phone', sa.Boolean(), nullable=False,
                                          server_default=sa.text('false')))
    op.add_column('fcm_tokens', sa.Column('last_registered_at', sa.DateTime(timezone=True),
                                          nullable=False, server_default=sa.func.now()))


def downgrade() -> None:
    op.drop_column('fcm_tokens', 'last_registered_at')
    op.drop_column('fcm_tokens', 'is_phone')
