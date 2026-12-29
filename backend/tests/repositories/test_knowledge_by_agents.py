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

"""KnowledgeRepository.get_by_agents answers for many agents what get_by_agent
answers for one."""

from uuid import uuid4

import pytest

from app.models.knowledge import Knowledge, SourceType
from app.models.knowledge_to_agent import KnowledgeToAgent
from app.repositories.knowledge import KnowledgeRepository


@pytest.fixture
def repo(db):
    return KnowledgeRepository(db)


@pytest.fixture
def sources(db, test_organization):
    rows = [Knowledge(source=f"https://{n}.example", source_type=SourceType.WEBSITE,
                      organization_id=test_organization.id) for n in range(4)]
    db.add_all(rows)
    db.commit()
    return rows


def _link(db, agent_id, *sources):
    for source in sources:
        db.add(KnowledgeToAgent(agent_id=agent_id, knowledge_id=source.id))
        db.commit()


def test_each_agent_gets_its_own_sources_in_id_order(repo, db, sources):
    one, two = uuid4(), uuid4()
    _link(db, one, sources[2], sources[0])
    _link(db, two, sources[0], sources[3])

    found = repo.get_by_agents([one, two])

    assert found == {one: [sources[0], sources[2]], two: [sources[0], sources[3]]}
    assert found == {agent_id: repo.get_by_agent(agent_id) for agent_id in (one, two)}


def test_the_limit_applies_to_each_agent(repo, db, sources):
    one, two = uuid4(), uuid4()
    _link(db, one, *reversed(sources))
    _link(db, two, *sources[1:])

    found = repo.get_by_agents([one, two], limit=2)

    assert found == {one: sources[:2], two: sources[1:3]}
    assert found == {agent_id: repo.get_by_agent(agent_id, limit=2) for agent_id in (one, two)}


def test_a_source_linked_twice_is_returned_once(repo, db, sources):
    agent_id = uuid4()
    _link(db, agent_id, sources[0], sources[0], sources[1])

    assert repo.get_by_agents([agent_id]) == {agent_id: sources[:2]}
    assert repo.get_by_agent(agent_id) == sources[:2]


def test_agents_without_sources_or_not_asked_for_are_left_out(repo, db, sources):
    asked, other, bare = uuid4(), uuid4(), uuid4()
    _link(db, asked, sources[0])
    _link(db, other, sources[1])

    assert repo.get_by_agents([asked, bare]) == {asked: [sources[0]]}


def test_no_agents_asked_for(repo):
    assert repo.get_by_agents([]) == {}
