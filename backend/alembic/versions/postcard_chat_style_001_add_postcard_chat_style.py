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

"""add POSTCARD chat style to agent_customizations

Adds the POSTCARD value to the `chatstyle` enum: a short, wide chat window.

Revision ID: postcard_chat_style_001
Revises: merge_hc_link_reply_001
Create Date: 2026-12-24 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'postcard_chat_style_001'
down_revision: Union[str, None] = 'merge_hc_link_reply_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    # Add the new value to the native Postgres `chatstyle` enum. ALTER TYPE ...
    # ADD VALUE cannot run inside a transaction block, so use an autocommit block.
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE chatstyle ADD VALUE IF NOT EXISTS 'POSTCARD'")


def downgrade() -> None:
    # Postgres cannot cleanly drop individual enum values; the added chatstyle
    # value is intentionally left in place.
    pass
