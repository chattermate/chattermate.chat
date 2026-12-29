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

"""add session_to_agents.ai_answers_while_waiting

A chat the AI handed over keeps getting its answers until someone takes it.

Revision ID: ai_answers_waiting_001
Revises: taught_answers_001
Create Date: 2026-12-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
# Keep revision ids under 32 characters: alembic_version.version_num is varchar(32).
revision: str = 'ai_answers_waiting_001'
down_revision: Union[str, None] = 'taught_answers_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # session_to_agents is written on every message: give up rather than queue them
    # all behind this ALTER if a long transaction holds the table (re-run the deploy)
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('session_to_agents', sa.Column(
        'ai_answers_while_waiting', sa.Boolean(), nullable=False, server_default='false'))


def downgrade() -> None:
    op.drop_column('session_to_agents', 'ai_answers_while_waiting')
