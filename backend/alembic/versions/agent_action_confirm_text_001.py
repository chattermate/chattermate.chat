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

"""add agent_actions.confirm_text

Revision ID: agent_action_confirm_text_001
Revises: channel_opt_outs_001
Create Date: 2026-11-30

The text an action's confirm card shows above its buttons (Markdown links
allowed), e.g. "I accept the [terms](https://...)". Null keeps today's card.
"""
from alembic import op
import sqlalchemy as sa

revision = 'agent_action_confirm_text_001'
down_revision = 'channel_opt_outs_001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('agent_actions', sa.Column('confirm_text', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('agent_actions', 'confirm_text')
