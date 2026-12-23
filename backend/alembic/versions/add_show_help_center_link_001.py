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

"""add agent_customizations.show_help_center_link

Revision ID: add_show_help_center_link_001
Revises: chat_export_001
Create Date: 2026-12-17

The widget's "Browse the help center" row, now a switch per agent. Defaults
true, so every widget keeps the row it shows today.
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_show_help_center_link_001'
down_revision = 'chat_export_001'
branch_labels = None
depends_on = None

COLUMN = 'show_help_center_link'


def _has_column() -> bool:
    """Development databases are shared between feature branches, so the column can
    already exist by the time this runs. Adding it twice would abort the upgrade."""
    inspector = sa.inspect(op.get_bind())
    return any(c['name'] == COLUMN for c in inspector.get_columns('agent_customizations'))


def upgrade() -> None:
    if _has_column():
        return
    op.add_column(
        'agent_customizations',
        sa.Column(COLUMN, sa.Boolean(), server_default=sa.text('true'), nullable=False),
    )


def downgrade() -> None:
    if _has_column():
        op.drop_column('agent_customizations', COLUMN)
