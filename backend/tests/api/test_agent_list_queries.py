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

from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import event

from app.models.agent import Agent, AgentCustomization, AgentType
from app.models.knowledge import Knowledge, SourceType
from app.models.knowledge_to_agent import KnowledgeToAgent
from app.models.user import UserGroup
# The agent API's own test app and fixtures
from tests.api.test_agent import client, test_permissions, test_role, test_user  # noqa: F401

LIST_URL = "/api/agents/list"


@contextmanager
def _recorded_queries(db):
    """The SQL statements sent while the block runs."""
    statements = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _add_agent(db, org_id, name: str) -> Agent:
    """An agent with one of everything the list shows."""
    agent = Agent(id=uuid4(), name=name, agent_type=AgentType.CUSTOMER_SUPPORT,
                  instructions=["Help"], organization_id=org_id)
    agent.customization = AgentCustomization(welcome_title=f"{name} welcome")
    agent.groups = [UserGroup(name=f"{name} group", organization_id=org_id)]
    source = Knowledge(source=f"https://{name}.example", source_type=SourceType.WEBSITE,
                       organization_id=org_id)
    agent.knowledge_links = [KnowledgeToAgent(knowledge=source)]
    db.add(agent)
    db.commit()
    return agent


def _list_agents(client, db):
    """The listed agents by name, and how many queries listing them took."""
    # Forget what the test itself loaded, or it would hide a lazy load
    db.expire_all()
    with _recorded_queries(db) as statements:
        response = client.get(LIST_URL)
    assert response.status_code == 200, response.text
    return {agent["name"]: agent for agent in response.json()}, len(statements)


def test_query_count_does_not_grow_with_agents(client, db, test_user):
    org_id = test_user.organization_id
    _add_agent(db, org_id, "first")
    listed, queries_for_one = _list_agents(client, db)
    assert list(listed) == ["first"]

    names = {"first", "second", "third", "fourth", "fifth"}
    for name in sorted(names - {"first"}):
        _add_agent(db, org_id, name)
    listed, queries_for_several = _list_agents(client, db)

    assert queries_for_several == queries_for_one
    assert set(listed) == names
    for name, agent in listed.items():
        assert agent["customization"]["welcome_title"] == f"{name} welcome"
        assert [group["name"] for group in agent["groups"]] == [f"{name} group"]
        assert [source["name"] for source in agent["knowledge"]] == [f"https://{name}.example"]


def test_an_agent_with_nothing_attached_is_listed_empty(client, db, test_user):
    db.add(Agent(name="bare", agent_type=AgentType.GENERAL, instructions=["Help"],
                 organization_id=test_user.organization_id))
    db.commit()

    listed, _ = _list_agents(client, db)

    assert listed["bare"]["knowledge"] == []
    assert listed["bare"]["groups"] == []
    assert listed["bare"]["customization"] is None


def test_no_agents_lists_nothing(client, db):
    listed, _ = _list_agents(client, db)
    assert listed == {}
