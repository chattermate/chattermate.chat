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

"""add the new-message chat notification preference

Revision ID: notify_new_message_001
Revises: add_agent_handover_message_001
Create Date: 2026-11-30

On by default, so existing users start hearing about customer replies in their
chats without changing anything.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'notify_new_message_001'
down_revision = 'add_agent_handover_message_001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('user_notification_settings',
                  sa.Column('notify_new_message', sa.Boolean(), nullable=False,
                            server_default=sa.true()))


def downgrade() -> None:
    op.drop_column('user_notification_settings', 'notify_new_message')
