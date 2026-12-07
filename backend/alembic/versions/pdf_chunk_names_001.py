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

"""name a PDF's chunks after its knowledge source

Revision ID: pdf_chunk_names_001
Revises: notify_new_message_001
Create Date: 2026-12-06

A PDF whose file name has a dot ("Price list v1.2.pdf") had its chunks named
after the name cut at the first dot ("Price list v1"), while its knowledge row
keeps the whole name. Linking, unlinking, deleting and editing the source find
its chunks by that name, so they missed every one, and the agents a source was
linked to since could not answer from it. Each chunk's filters already carry
the source's whole name, which tells apart two sources that were cut to the
same name. Renamed chunks get the agents the source is linked to now.

Deleting such a source left its chunks behind, still answered by the agents
it had been linked to. Cut-named chunks whose source is gone are removed.
"""
import json

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'pdf_chunk_names_001'
down_revision = 'notify_new_message_001'
branch_labels = None
depends_on = None

SOURCES = sa.text(
    "SELECT id, source, schema, table_name FROM knowledge "
    "WHERE source_type = 'FILE' AND strpos(source, '.') > 0 "
    "AND schema IS NOT NULL AND table_name IS NOT NULL"
)

TABLE_EXISTS = sa.text("SELECT to_regclass(:qualified) IS NOT NULL")

LINKED_AGENTS = sa.text(
    "SELECT agent_id::text FROM knowledge_to_agents WHERE knowledge_id = :id ORDER BY 1"
)

# Agent ids are written the way app/services/knowledge_vector_links.py writes
# them: into filters, which retrieval reads, and into meta_data.
RENAME = (
    'UPDATE "{schema}"."{table}" SET name = :source, '
    "filters = jsonb_set(filters, '{{agent_id}}', CAST(:agent_ids AS jsonb)), "
    "meta_data = CASE WHEN jsonb_typeof(meta_data) = 'object' "
    "THEN jsonb_set(meta_data, '{{agent_id}}', CAST(:agent_ids AS jsonb)) "
    "ELSE jsonb_build_object('agent_id', CAST(:agent_ids AS jsonb)) END "
    "WHERE name = split_part(:source, '.', 1) AND filters->>'name' = :source"
)

# Every vector table (the columns agno's PgVector makes), including those of
# organizations with no source left
VECTOR_COLUMNS = ('name', 'filters', 'embedding', 'content_hash')
VECTOR_TABLES = sa.text(
    "SELECT table_schema, table_name FROM information_schema.columns "
    "WHERE table_schema IN (SELECT DISTINCT schema FROM knowledge WHERE schema IS NOT NULL) "
    f"AND column_name IN {VECTOR_COLUMNS} "
    f"GROUP BY table_schema, table_name HAVING count(*) = {len(VECTOR_COLUMNS)}"
)

# A chunk named after its source cut at the first dot, whose source no longer
# exists in that table
DELETE_ORPHANS = (
    'DELETE FROM "{schema}"."{table}" t '
    "WHERE t.name <> t.filters->>'name' "
    "AND t.name = split_part(t.filters->>'name', '.', 1) "
    "AND NOT EXISTS (SELECT 1 FROM knowledge k WHERE k.schema = :schema "
    "AND k.table_name = :table AND k.source = t.filters->>'name')"
)


def upgrade() -> None:
    rename_chunks()
    delete_orphaned_chunks()


def rename_chunks() -> None:
    conn = op.get_bind()
    for knowledge_id, source, schema, table in conn.execute(SOURCES).fetchall():
        if not conn.execute(TABLE_EXISTS, {"qualified": f'"{schema}"."{table}"'}).scalar():
            continue
        agent_ids = conn.execute(LINKED_AGENTS, {"id": knowledge_id}).scalars().all()
        conn.execute(
            sa.text(RENAME.format(schema=schema, table=table)),
            {"source": source, "agent_ids": json.dumps(agent_ids)},
        )


def delete_orphaned_chunks() -> None:
    conn = op.get_bind()
    for schema, table in conn.execute(VECTOR_TABLES).fetchall():
        conn.execute(
            sa.text(DELETE_ORPHANS.format(schema=schema, table=table)),
            {"schema": schema, "table": table},
        )


def downgrade() -> None:
    # The cut names were wrong, and the removed chunks belonged to deleted sources.
    pass
