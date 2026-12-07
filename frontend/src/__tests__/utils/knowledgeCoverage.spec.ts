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

import { describe, it, expect } from 'vitest'
import { agentsLeftWithout, agentsWithoutKnowledge, joinNames, unlinkedSources } from '@/utils/knowledgeCoverage'

const SALES = { id: 'a-1', name: 'Sales' }
const SUPPORT = { id: 'a-2', name: 'Support' }
const site = (id: number, agents = [SALES]) => ({ id, name: `https://s${id}.example`, agents })

describe('unlinkedSources', () => {
  it('lists the sources no agent answers from', () => {
    expect(unlinkedSources([site(1), site(2, [])]).map((s) => s.id)).toEqual([2])
  })

  it('leaves out one still being crawled: it may be linked when it finishes', () => {
    const crawling = [{ source: 'https://s2.example', status: 'processing' as const, agent_id: null, knowledge_id: null }]
    expect(unlinkedSources([site(2, [])], crawling)).toEqual([])
  })

  it('matches an in-flight PDF by its source id, not its file path', () => {
    const pdf = [{ source: '/tmp/abc_guide.pdf', status: 'processing' as const, agent_id: null, knowledge_id: 2 }]
    expect(unlinkedSources([site(2, [])], pdf)).toEqual([])
  })

  it('a failed crawl does not excuse it', () => {
    const failed = [{ source: 'https://s2.example', status: 'failed' as const, agent_id: null, knowledge_id: null }]
    expect(unlinkedSources([site(2, [])], failed).map((s) => s.id)).toEqual([2])
  })
})

describe('agentsWithoutKnowledge', () => {
  it('names agents linked to no source', () => {
    expect(agentsWithoutKnowledge([SALES, SUPPORT], [site(1)])).toEqual([SUPPORT])
  })

  it('an agent with a crawl on its way is not without knowledge', () => {
    const queued = [{ source: 'https://new.example', status: 'pending' as const, agent_id: SUPPORT.id, knowledge_id: null }]
    expect(agentsWithoutKnowledge([SALES, SUPPORT], [site(1)], queued)).toEqual([])
  })

  it('every agent is without knowledge when there are no sources', () => {
    expect(agentsWithoutKnowledge([SALES], [])).toEqual([SALES])
  })
})

describe('agentsLeftWithout', () => {
  it('names the agents for whom this is the only source', () => {
    const only = site(1, [SALES, SUPPORT])
    expect(agentsLeftWithout(only, [only, site(2, [SUPPORT])])).toEqual([SALES])
  })

  it('names nobody for an unlinked source', () => {
    expect(agentsLeftWithout(site(1, []), [site(1, [])])).toEqual([])
  })
})

describe('joinNames', () => {
  it('reads like a sentence', () => {
    expect(joinNames([])).toBe('')
    expect(joinNames(['A'])).toBe('A')
    expect(joinNames(['A', 'B'])).toBe('A and B')
    expect(joinNames(['A', 'B', 'C'])).toBe('A, B and C')
  })
})
