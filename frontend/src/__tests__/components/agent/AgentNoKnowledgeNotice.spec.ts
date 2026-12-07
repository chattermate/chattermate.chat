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

// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const kb = vi.hoisted(() => ({ getKnowledgeByAgent: vi.fn(), getAgentQueueItems: vi.fn() }))
vi.mock('@/services/knowledge', () => ({ knowledgeService: kb }))

import AgentNoKnowledgeNotice from '@/components/agent/AgentNoKnowledgeNotice.vue'

const total = (n: number) => ({ knowledge: [], pagination: { total: n } })
const mountNotice = async (tab = 'agent') => {
  const wrapper = mount(AgentNoKnowledgeNotice, { props: { agentId: 'agent-1', tab } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  kb.getKnowledgeByAgent.mockResolvedValue(total(0))
  kb.getAgentQueueItems.mockResolvedValue({ queue_items: [] })
})

describe('AgentNoKnowledgeNotice', () => {
  it('warns on any tab while the agent has no knowledge, and opens Knowledge', async () => {
    const wrapper = await mountNotice('preview')
    expect(wrapper.text()).toContain('This agent has no knowledge linked, so it can only give general answers.')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('open-knowledge')).toHaveLength(1)
  })

  it('leaves the Knowledge tab to its own banner', async () => {
    expect((await mountNotice('knowledge')).find('.no-kb').exists()).toBe(false)
  })

  it('is quiet once a source is linked', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(total(2))
    expect((await mountNotice()).find('.no-kb').exists()).toBe(false)
  })

  it('is quiet while its first crawl runs, but not after it failed', async () => {
    kb.getAgentQueueItems.mockResolvedValue({ queue_items: [{ id: 1, status: 'processing' }] })
    expect((await mountNotice()).find('.no-kb').exists()).toBe(false)
    kb.getAgentQueueItems.mockResolvedValue({ queue_items: [{ id: 1, status: 'failed' }] })
    expect((await mountNotice()).find('.no-kb').exists()).toBe(true)
  })

  it('checks again on a tab change, so linking in Knowledge clears it', async () => {
    const wrapper = await mountNotice('agent')
    expect(wrapper.find('.no-kb').exists()).toBe(true)
    await wrapper.setProps({ tab: 'knowledge' })
    kb.getKnowledgeByAgent.mockResolvedValue(total(1))
    await wrapper.setProps({ tab: 'agent' })
    await flushPromises()
    expect(wrapper.find('.no-kb').exists()).toBe(false)
  })

  it('a slow, older check cannot overwrite a newer answer', async () => {
    let releaseOld: (v: unknown) => void = () => {}
    kb.getKnowledgeByAgent.mockReturnValueOnce(new Promise((r) => { releaseOld = r }))
    const wrapper = mount(AgentNoKnowledgeNotice, { props: { agentId: 'agent-1', tab: 'agent' } })
    kb.getKnowledgeByAgent.mockResolvedValueOnce(total(1))
    await wrapper.setProps({ tab: 'preview' })
    await flushPromises()
    releaseOld(total(0))
    await flushPromises()
    expect(wrapper.find('.no-kb').exists()).toBe(false)
  })

  it('says nothing if the check fails', async () => {
    kb.getKnowledgeByAgent.mockRejectedValue(new Error('down'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    expect((await mountNotice()).find('.no-kb').exists()).toBe(false)
  })
})
