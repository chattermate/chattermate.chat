"""Whether a new ticket has anything for an automatic investigation to look at."""

from types import SimpleNamespace
from uuid import uuid4

from app.models.mcp_tool import MCPTransportType
from app.repositories.mcp_tool import MCPToolRepository
from app.workers.ticket_investigator import _has_investigation_sources


def test_a_switched_off_connector_is_not_an_investigation_source(db):
    org_id = uuid4()
    repo = MCPToolRepository(db)
    tool = repo.create_mcp_tool(name="Logs", transport_type=MCPTransportType.HTTP,
                                url="https://example.com/mcp", organization_id=org_id)
    ticket = SimpleNamespace(organization_id=org_id)
    settings_row = SimpleNamespace(investigation_mcp_tool_ids=[tool.id])
    assert _has_investigation_sources(db, ticket, settings_row)

    repo.update_mcp_tool(tool.id, enabled=False)
    assert not _has_investigation_sources(db, ticket, settings_row)
