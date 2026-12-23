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

"""remember a ticket's status before an AI run

Revision ID: run_previous_status_001
Revises: merge_hc_link_reply_001
Create Date: 2026-12-23

investigation_runs.previous_status lets a worker that restarts mid-run put the
ticket back where it was, instead of always reopening it.
"""
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = 'run_previous_status_001'
down_revision = 'merge_hc_link_reply_001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('investigation_runs', sa.Column('previous_status', sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column('investigation_runs', 'previous_status')
