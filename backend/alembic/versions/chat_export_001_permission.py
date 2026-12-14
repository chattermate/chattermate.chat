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

"""export_chats permission

Revision ID: chat_export_001
Revises: ai_pause_001
Create Date: 2026-12-14

Exporting conversations (CSV/JSON) copies them out of the product, so it is a
permission of its own rather than part of reading them. Roles that can already
see every conversation (view_all_chats, or super_admin) get it, matched by
capability rather than name like b7c4e91a2d38, so every org's admin role can
export on deploy. Agents scoped to their own chats don't, until an admin grants
it. Re-runnable: every insert is guarded by NOT EXISTS.
"""

from typing import Sequence, Union

from alembic import op

# Keep revision ids under 32 characters: alembic_version.version_num is varchar(32).
revision: str = 'chat_export_001'
down_revision: Union[str, None] = 'ai_pause_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PERMISSION = 'export_chats'
DESCRIPTION = 'Can export conversations'
HELD_BY = ('view_all_chats', 'super_admin')


def upgrade() -> None:
    op.execute(
        f"""
        INSERT INTO permissions (name, description)
        SELECT '{PERMISSION}', '{DESCRIPTION}'
        WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = '{PERMISSION}')
        """
    )
    held_by = ", ".join(f"'{name}'" for name in HELD_BY)
    op.execute(
        f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT DISTINCT r.id, target.id
        FROM roles r
        JOIN role_permissions rp ON rp.role_id = r.id
        JOIN permissions held ON held.id = rp.permission_id
        CROSS JOIN permissions target
        WHERE target.name = '{PERMISSION}'
          AND held.name IN ({held_by})
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions existing
              WHERE existing.role_id = r.id
                AND existing.permission_id = target.id
          )
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DELETE FROM role_permissions
        WHERE permission_id IN (SELECT id FROM permissions WHERE name = '{PERMISSION}')
        """
    )
    op.execute(f"DELETE FROM permissions WHERE name = '{PERMISSION}'")
