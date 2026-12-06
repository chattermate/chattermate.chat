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
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.agent import Agent, AgentType
from app.models.knowledge import Knowledge, SourceType
from app.models.knowledge_to_agent import KnowledgeToAgent
from app.services import knowledge_source_agent
from app.workers import knowledge_processor


@pytest.fixture
def vector_adds(monkeypatch):
    """Records the vector-filter updates instead of running them."""
    calls = []
    monkeypatch.setattr(
        knowledge_source_agent.knowledge_vector_links, "add_agent",
        lambda db, knowledge, agent_id: calls.append((knowledge.id, agent_id)),
    )
    return calls


def make_agent(db, org_id, name="Agent"):
    agent = Agent(id=uuid4(), name=name, display_name=name, agent_type=AgentType.CUSTOMER_SUPPORT,
                  instructions=["Help"], is_active=True, organization_id=org_id)
    db.add(agent)
    db.commit()
    return agent


def make_source(db, org_id, source, agent=None, source_type=SourceType.WEBSITE):
    knowledge = Knowledge(organization_id=org_id, source=source, source_type=source_type)
    db.add(knowledge)
    db.flush()
    if agent:
        db.add(KnowledgeToAgent(knowledge_id=knowledge.id, agent_id=agent.id))
    db.commit()
    return knowledge


def linked_agents(db, knowledge):
    db.refresh(knowledge)
    return {link.agent_id for link in knowledge.agent_links}


def test_the_first_agent_gets_every_unlinked_source(db, test_organization_id, vector_adds):
    waiting = make_source(db, test_organization_id, "https://a.example")
    pasted = make_source(db, test_organization_id, "Pasted FAQ")
    agent = make_agent(db, test_organization_id)

    linked = knowledge_source_agent.link_waiting_sources(db, test_organization_id, agent.id)
    db.commit()

    assert {k.id for k in linked} == {waiting.id, pasted.id}
    assert linked_agents(db, waiting) == {agent.id}
    assert linked_agents(db, pasted) == {agent.id}
    assert sorted(vector_adds) == sorted([(waiting.id, agent.id), (pasted.id, agent.id)])


def test_a_new_agent_next_to_others_gets_nothing(db, test_organization_id, vector_adds):
    first = make_agent(db, test_organization_id, "First")
    waiting = make_source(db, test_organization_id, "https://a.example")
    second = make_agent(db, test_organization_id, "Second")

    assert knowledge_source_agent.link_waiting_sources(db, test_organization_id, second.id) == []
    assert linked_agents(db, waiting) == set()
    assert vector_adds == []
    assert first  # several agents: the Knowledge page asks which one


def test_another_organizations_sources_are_left_alone(db, test_organization_id, vector_adds):
    elsewhere = make_source(db, uuid4(), "https://other.example")
    agent = make_agent(db, test_organization_id)

    assert knowledge_source_agent.link_waiting_sources(db, test_organization_id, agent.id) == []
    assert linked_agents(db, elsewhere) == set()


def test_a_linked_source_is_not_linked_again(db, test_organization_id, vector_adds):
    agent = make_agent(db, test_organization_id)
    mine = make_source(db, test_organization_id, "https://a.example", agent=agent)

    assert knowledge_source_agent.link_waiting_sources(db, test_organization_id, agent.id) == []
    assert linked_agents(db, mine) == {agent.id}


def queue_item(org_id, source, agent_id=None, source_type="website"):
    return SimpleNamespace(organization_id=org_id, source=source, agent_id=agent_id, source_type=source_type)


@pytest.fixture
def vector_syncs(monkeypatch, vector_adds):
    calls = []
    monkeypatch.setattr(
        knowledge_processor.knowledge_vector_links, "sync_agent_ids",
        lambda db, knowledge, agent_ids: calls.append((knowledge.source, agent_ids)),
    )
    return calls


def test_a_crawl_finishing_after_the_first_agent_is_linked_to_it(db, test_organization_id, vector_syncs):
    # Queued while the org had no agent; the agent came while it was read
    source = make_source(db, test_organization_id, "https://a.example")
    agent = make_agent(db, test_organization_id)

    knowledge_processor._sync_vector_agent_links(db, queue_item(test_organization_id, source.source))

    assert linked_agents(db, source) == {agent.id}
    assert vector_syncs == [(source.source, [str(agent.id)])]


@pytest.mark.parametrize("source_type,queued,stored", [
    ("pdf_file", "/app/temp/3f2a_price-list.pdf", "3f2a_price-list"),
    ("pdf_url", "https://bucket.example/knowledge/org/3f2a_price%20list.pdf?X-Amz-Signature=abc", "3f2a_price list"),
])
def test_a_pdf_finishing_after_the_first_agent_is_linked_to_it(
        db, test_organization_id, vector_syncs, source_type, queued, stored):
    # A PDF is queued by its path or URL but stored under its file name
    source = make_source(db, test_organization_id, stored, source_type=SourceType.FILE)
    agent = make_agent(db, test_organization_id)

    knowledge_processor._sync_vector_agent_links(
        db, queue_item(test_organization_id, queued, source_type=source_type))

    assert linked_agents(db, source) == {agent.id}
    assert vector_syncs == [(stored, [str(agent.id)])]


@pytest.mark.parametrize("agents", [0, 2])
def test_a_crawl_with_no_single_agent_to_go_to_stays_unlinked(db, test_organization_id, vector_syncs, agents):
    source = make_source(db, test_organization_id, "https://a.example")
    for n in range(agents):
        make_agent(db, test_organization_id, f"Agent {n}")

    knowledge_processor._sync_vector_agent_links(db, queue_item(test_organization_id, source.source))

    assert linked_agents(db, source) == set()
    assert vector_syncs == [(source.source, [])]


def test_a_crawl_queued_for_an_agent_keeps_its_links(db, test_organization_id, vector_syncs):
    chosen = make_agent(db, test_organization_id, "Chosen")
    source = make_source(db, test_organization_id, "https://a.example", agent=chosen)

    knowledge_processor._sync_vector_agent_links(
        db, queue_item(test_organization_id, source.source, agent_id=chosen.id))

    assert linked_agents(db, source) == {chosen.id}


def test_a_crawl_of_an_unlinked_source_queued_for_an_agent_is_left_as_is(db, test_organization_id, vector_syncs):
    # The queue named an agent, so whatever happened to the link since was a choice
    agent = make_agent(db, test_organization_id)
    source = make_source(db, test_organization_id, "https://a.example")

    knowledge_processor._sync_vector_agent_links(
        db, queue_item(test_organization_id, source.source, agent_id=agent.id))

    assert linked_agents(db, source) == set()
