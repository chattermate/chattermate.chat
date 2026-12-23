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

"""merge help-center-link and reply-client-id migration heads

Revision ID: merge_hc_link_reply_001
Revises: add_show_help_center_link_001, chat_reply_client_id_001
Create Date: 2026-12-19

The help center switch branched from chat_export_001 while main added
chat_reply_client_id_001, leaving two alembic heads. This no-op merge rejoins
them so `alembic upgrade head` (used by the deploy) has a single target.
"""
from alembic import op  # noqa: F401
import sqlalchemy as sa  # noqa: F401

# revision identifiers, used by Alembic.
revision = 'merge_hc_link_reply_001'
down_revision = ('add_show_help_center_link_001', 'chat_reply_client_id_001')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
