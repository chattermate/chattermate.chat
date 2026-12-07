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

Which agent a new knowledge source is for.

Agents only answer from sources linked to them. A source added without an
agent (the organization's Knowledge page, the API) stays unused until someone
links it, and in an organization with one agent nobody thinks to: its agent
silently answers from nothing. So there, the source goes to that agent.

The same holds when the organization has no agent yet: what it added waits,
and goes to its first agent.
"""
from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.knowledge import Knowledge
from app.models.knowledge_to_agent import KnowledgeToAgent
from app.repositories.agent import AgentRepository
from app.repositories.knowledge import KnowledgeRepository
from app.services import knowledge_vector_links

logger = get_logger(__name__)


def resolve_source_agent(db: Session, org_id: UUID, agent_id: Optional[str]) -> Optional[UUID]:
    """The agent to link a new source to, or None to leave it unlinked.

    An explicit agent_id must be a UUID (400) of this organization's agent
    (404, so another tenant's agent is not revealed). Without one, the
    organization's only agent; with none or several, no agent.
    """
    repo = AgentRepository(db)
    if agent_id:
        try:
            agent_uuid = UUID(str(agent_id))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid agent_id")
        if not repo.get_agent_in_org(agent_uuid, org_id):
            raise HTTPException(status_code=404, detail="Agent not found")
        return agent_uuid
    return only_agent_id(db, org_id)


def only_agent_id(db: Session, org_id: UUID) -> Optional[UUID]:
    """The organization's agent when it has exactly one, else None."""
    # Two is enough to tell "only one" from "several"
    agent_ids = AgentRepository(db).get_agent_ids(org_id, limit=2)
    return agent_ids[0] if len(agent_ids) == 1 else None


def link_sources(db: Session, sources: List[Knowledge], agent_id: UUID) -> None:
    """Link each source to agent_id: the link row and the vector filters
    together. Does not commit, so the caller's transaction holds both."""
    for knowledge in sources:
        knowledge.agent_links.append(KnowledgeToAgent(agent_id=agent_id))
        knowledge_vector_links.add_agent(db, knowledge, agent_id)
    if sources:
        logger.info("Linked %d unlinked knowledge source(s) to agent %s", len(sources), agent_id)


def link_waiting_sources(db: Session, org_id: UUID, agent_id: UUID) -> List[Knowledge]:
    """When agent_id is the organization's only agent, link every source no
    agent uses to it, and return them. Does not commit."""
    if only_agent_id(db, org_id) != agent_id:
        return []
    sources = KnowledgeRepository(db).get_unlinked(org_id)
    link_sources(db, sources, agent_id)
    return sources
