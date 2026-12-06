/*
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
*/
import type { KnowledgeLinkedAgent, QueueItem } from '@/types/knowledge'

/**
 * Agents answer only from sources linked to them. These say, from what the
 * organization's Knowledge page already holds, which sources no agent answers
 * from and which agents have nothing to answer from.
 */

/** Just what is needed to know which agents a source reaches. */
export interface CoveredSource {
  id: number
  name: string
  agents: KnowledgeLinkedAgent[]
}

type InFlight = Pick<QueueItem, 'source' | 'status' | 'agent_id' | 'knowledge_id'>

const inFlight = (item: InFlight) => item.status === 'pending' || item.status === 'processing'

/**
 * Sources linked to no agent. A source whose crawl is still running is left
 * out: it may be linked when the crawl finishes.
 */
export function unlinkedSources<T extends CoveredSource>(sources: T[], queue: InFlight[] = []): T[] {
  // A PDF's queue `source` is a file path, so match on the source id as well
  const active = queue.filter(inFlight)
  const crawlingNames = new Set(active.map((q) => q.source))
  const crawlingIds = new Set(active.map((q) => q.knowledge_id).filter((id) => id != null))
  return sources.filter((s) => !s.agents?.length && !crawlingNames.has(s.name) && !crawlingIds.has(s.id))
}

/**
 * Agents linked to no source. An agent with a crawl on its way is left out:
 * it is about to have knowledge.
 */
export function agentsWithoutKnowledge(
  agents: KnowledgeLinkedAgent[],
  sources: CoveredSource[],
  queue: InFlight[] = [],
): KnowledgeLinkedAgent[] {
  const covered = new Set<string>()
  for (const source of sources) for (const agent of source.agents || []) covered.add(agent.id)
  for (const item of queue) if (inFlight(item) && item.agent_id) covered.add(item.agent_id)
  return agents.filter((a) => !covered.has(a.id))
}

/** Agents for whom `source` is the only source: deleting it leaves them with none. */
export function agentsLeftWithout(source: CoveredSource, sources: CoveredSource[]): KnowledgeLinkedAgent[] {
  return (source.agents || []).filter(
    (agent) => !sources.some((other) => other.id !== source.id && other.agents?.some((a) => a.id === agent.id)),
  )
}

/** "Sales", "Sales and Support", "Sales, Support and Billing". */
export function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? ''
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}
