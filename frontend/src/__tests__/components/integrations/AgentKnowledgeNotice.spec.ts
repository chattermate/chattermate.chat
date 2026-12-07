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
import { createRouter, createMemoryHistory } from 'vue-router'

const kb = vi.hoisted(() => ({ getKnowledgeByAgent: vi.fn(), getAgentQueueItems: vi.fn() }))
vi.mock('@/services/knowledge', () => ({ knowledgeService: kb }))

import AgentKnowledgeNotice from '@/components/integrations/AgentKnowledgeNotice.vue'

const page = (total: number) => ({ knowledge: [], pagination: { total } })
const notice = async (agentId = 'agent-1') => {
  const wrapper = mount(AgentKnowledgeNotice, {
    props: { agentId },
    global: { plugins: [createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: {} }] })] },
  })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  kb.getKnowledgeByAgent.mockResolvedValue(page(0))
  kb.getAgentQueueItems.mockResolvedValue({ queue_items: [] })
})

describe('AgentKnowledgeNotice', () => {
  it('warns when the chosen agent has nothing to answer from', async () => {
    const wrapper = await notice()
    expect(wrapper.text()).toContain('This agent has no knowledge yet')
    // A new tab: leaving the dialog before Assign agent would leave the channel with no agent
    const link = wrapper.get('a')
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('href')).toBe('/ai-agents?agent=agent-1&tab=knowledge')
    expect(wrapper.text()).toContain('Add knowledge')
  })

  it('is quiet when the agent has a source', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page(1))
    expect((await notice()).find('[data-testid="agent-knowledge-notice"]').exists()).toBe(false)
  })

  it('is quiet while a crawl for the agent is still running', async () => {
    kb.getAgentQueueItems.mockResolvedValue({ queue_items: [{ status: 'processing' }] })
    expect((await notice()).find('[data-testid="agent-knowledge-notice"]').exists()).toBe(false)
  })

  it('still warns when its only crawl failed', async () => {
    kb.getAgentQueueItems.mockResolvedValue({ queue_items: [{ status: 'failed' }] })
    expect((await notice()).text()).toContain('This agent has no knowledge yet')
  })

  it('checks again when another agent is picked', async () => {
    const wrapper = await notice('bare-agent')
    expect(wrapper.text()).toContain('no knowledge yet')
    kb.getKnowledgeByAgent.mockResolvedValue(page(3))
    await wrapper.setProps({ agentId: 'taught-agent' })
    await flushPromises()
    expect(kb.getKnowledgeByAgent).toHaveBeenLastCalledWith('taught-agent', 1, 1)
    expect(wrapper.text()).not.toContain('no knowledge yet')
  })

  it('says nothing when the check fails', async () => {
    kb.getKnowledgeByAgent.mockRejectedValue(new Error('offline'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    expect((await notice()).text()).toBe('')
  })
})
