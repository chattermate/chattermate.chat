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

const kb = vi.hoisted(() => ({
  getKnowledgeByAgent: vi.fn(),
  getKnowledgeByOrganization: vi.fn(),
  getAgentQueueItems: vi.fn(),
  getOrgQueueItems: vi.fn(),
  addUrls: vi.fn(),
  deleteKnowledge: vi.fn(),
  linkToAgent: vi.fn(),
}))
const agents = vi.hoisted(() => ({ getOrganizationAgents: vi.fn() }))
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), custom: vi.fn(), dismiss: vi.fn() }))

vi.mock('@/services/knowledge', () => ({ knowledgeService: kb }))
vi.mock('@/services/agent', () => ({ agentService: agents }))
vi.mock('vue-sonner', () => ({ toast }))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: false, loadModule: vi.fn(), moduleImports: {}, enterpriseComponent: () => ({ render: () => null }),
  }),
}))

import KnowledgeExplorer from '@/components/knowledge/KnowledgeExplorer.vue'

const ORG = 'org-1'
const AGENT = 'agent-1'
const LIMIT = 'Cannot add URLs: Maximum number of knowledge sources (1) would be exceeded'
const STAGING = { id: 413, name: 'https://reportage-alpha.vercel.app/en', type: 'website', agents: [], pages: [] }
const page = (knowledge: unknown[]) => ({ knowledge, pagination: { total: knowledge.length } })

const mountExplorer = async (mode: 'agent' | 'org') => {
  const wrapper = mount(KnowledgeExplorer, {
    props: { mode, organizationId: ORG, agentId: mode === 'agent' ? AGENT : undefined },
    global: { stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
  })
  await flushPromises()
  return wrapper
}
type Wrapper = Awaited<ReturnType<typeof mountExplorer>>
const warning = (wrapper: Wrapper) => wrapper.find('.banner--warn')

const addSite = async (wrapper: Wrapper, url = 'https://reportagebeyondeg.com') => {
  await wrapper.findAll('button').find((b) => b.text() === 'Add source')!.trigger('click')
  await wrapper.find('#kb-add-url').setValue(url)
}
const clickAdd = async (wrapper: Wrapper) => {
  await wrapper.find('.modal button.btn--primary').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  kb.getKnowledgeByAgent.mockResolvedValue(page([]))
  kb.getKnowledgeByOrganization.mockResolvedValue(page([]))
  kb.getAgentQueueItems.mockResolvedValue({ queue_items: [] })
  kb.getOrgQueueItems.mockResolvedValue({ queue_items: [] })
  kb.addUrls.mockResolvedValue({ queue_items: [{ id: 1, status: 'pending' }] })
  kb.deleteKnowledge.mockResolvedValue({})
  agents.getOrganizationAgents.mockResolvedValue([])
})

describe('KnowledgeExplorer: an agent with no knowledge', () => {
  it('warns, and points at the organization’s unlinked sources', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING, { ...STAGING, id: 414 }]))
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).text()).toContain('This agent isn’t using any knowledge')
    expect(warning(wrapper).text()).toContain('Your organization has 2 sources it could use.')

    await warning(wrapper).find('.banner__action').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'KnowledgeLinkModal' }).exists()).toBe(true)
  })

  it('counts every organization source, not just the first page', async () => {
    // The count is read from a one-row page: the server's total is what matters
    kb.getKnowledgeByOrganization.mockResolvedValue({ knowledge: [STAGING], pagination: { total: 12, total_pages: 12 } })
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).text()).toContain('Your organization has 12 sources it could use.')
  })

  it('with nothing in the organization either, offers to add a source', async () => {
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).text()).not.toContain('could use')
    await warning(wrapper).find('.banner__action').trigger('click')
    expect(wrapper.find('#kb-add-url').exists()).toBe(true)
  })

  it('is quiet while its first crawl is still running', async () => {
    kb.getAgentQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: 'https://x.com', source_type: 'website', status: 'processing', created_at: '' }],
    })
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).exists()).toBe(false)
  })

  it('still warns when its only crawl failed', async () => {
    kb.getAgentQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: 'https://x.com', source_type: 'website', status: 'failed', created_at: '' }],
    })
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).exists()).toBe(true)
  })

  it('is quiet once a source is linked', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page([STAGING]))
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).exists()).toBe(false)
  })

  it('if the organization count fails to load, still warns (without a count)', async () => {
    kb.getKnowledgeByOrganization.mockRejectedValue(new Error('down'))
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).text()).toContain('can only give general answers')
    expect(warning(wrapper).text()).not.toContain('could use')
  })

  it('is not claimed when the agent’s sources failed to load', async () => {
    kb.getKnowledgeByAgent.mockRejectedValue(new Error('down'))
    const wrapper = await mountExplorer('agent')
    expect(warning(wrapper).exists()).toBe(false)
    expect(wrapper.find('.banner[role="alert"]').text()).toContain('Failed to load knowledge sources')
  })

  it('never shows on the organization page', async () => {
    const wrapper = await mountExplorer('org')
    expect(warning(wrapper).exists()).toBe(false)
  })
})

describe('KnowledgeExplorer: the organization page', () => {
  it('flags a source no agent answers from', async () => {
    agents.getOrganizationAgents.mockResolvedValue([{ id: AGENT, name: 'reportage', display_name: 'Reportage' }])
    kb.getKnowledgeByOrganization.mockResolvedValue(
      page([STAGING, { ...STAGING, id: 414, name: 'https://reportagebeyondeg.com', agents: [{ id: AGENT, name: 'Reportage' }] }]),
    )
    const wrapper = await mountExplorer('org')
    const rows = wrapper.findAll('.src__row')
    expect(rows[0].find('.unlinked').text()).toBe('No agent')
    expect(rows[1].find('.unlinked').exists()).toBe(false)
  })

  it('with no agents yet, tags no row but says the first agent will answer from it', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    const wrapper = await mountExplorer('org')
    expect(wrapper.find('.unlinked').exists()).toBe(false)
    expect(wrapper.find('.coverage').text()).toContain('because you have no agent. Your first agent will.')
  })

  it('says nothing about agents when the agent list failed to load', async () => {
    agents.getOrganizationAgents.mockRejectedValue(new Error('500'))
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    const wrapper = await mountExplorer('org')
    expect(wrapper.find('.coverage').exists()).toBe(false)
  })

  it('asks which agent when there are several, and sends that agent', async () => {
    agents.getOrganizationAgents.mockResolvedValue([
      { id: 'a-1', name: 'sales', display_name: 'Sales' },
      { id: 'a-2', name: 'support', display_name: '' },
    ])
    const wrapper = await mountExplorer('org')
    await addSite(wrapper)
    expect(wrapper.findAll('#kb-add-agent option').map((o) => o.text())).toContain('support')
    await wrapper.find('#kb-add-agent').setValue('a-2')
    await clickAdd(wrapper)
    expect(kb.addUrls).toHaveBeenCalledWith(ORG, ['https://reportagebeyondeg.com'], 'a-2', undefined, undefined, 'host')
  })
})

describe('KnowledgeExplorer: replacing a source at the plan limit', () => {
  const refuseOnce = () => kb.addUrls.mockRejectedValueOnce(new Error(LIMIT))

  it('the agent tab’s refused add offers the organization’s sources to replace, not a dead-end toast', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    refuseOnce()
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)

    expect(toast.error).not.toHaveBeenCalled()
    expect(wrapper.find('.limit__name').text()).toBe(STAGING.name)
  })

  it('replace deletes the old source, then adds the new one to this agent', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    refuseOnce()
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)

    await wrapper.find('.limit__replace').trigger('click')
    await flushPromises()
    expect(kb.deleteKnowledge).toHaveBeenCalledWith(413)
    expect(kb.addUrls).toHaveBeenLastCalledWith(ORG, ['https://reportagebeyondeg.com'], AGENT, undefined, undefined, 'host')
    expect(kb.deleteKnowledge.mock.invocationCallOrder[0]).toBeLessThan(kb.addUrls.mock.invocationCallOrder[1])
    expect(wrapper.find('.modal').exists()).toBe(false)
  })

  it('if the delete fails, nothing is added and the dialog stays open', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    refuseOnce()
    kb.deleteKnowledge.mockRejectedValueOnce(new Error('Delete failed'))
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)

    await wrapper.find('.limit__replace').trigger('click')
    await flushPromises()
    expect(kb.addUrls).toHaveBeenCalledTimes(1)
    expect(toast.error).toHaveBeenCalledWith('Could not replace source', { description: 'Delete failed' })
    expect(wrapper.find('.modal').exists()).toBe(true)
  })

  it('if the new add fails after the delete, the deleted source leaves the list', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    kb.getKnowledgeByAgent.mockResolvedValueOnce(page([STAGING])).mockResolvedValue(page([]))
    refuseOnce()
    kb.addUrls.mockRejectedValueOnce(new Error('Failed to add URLs'))
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)

    await wrapper.find('.limit__replace').trigger('click')
    await flushPromises()
    expect(kb.deleteKnowledge).toHaveBeenCalledWith(413)
    expect(toast.error).toHaveBeenCalledWith('Could not add source', { description: 'Failed to add URLs' })
    expect(wrapper.find('.grid__tree').text()).not.toContain(STAGING.name)
  })

  it('reopening the dialog starts clean', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    refuseOnce()
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)
    await wrapper.find('.modal .btn--ghost').trigger('click')

    await addSite(wrapper)
    expect(wrapper.find('.limit').exists()).toBe(false)
  })

  it('other failures keep the plain error toast', async () => {
    kb.addUrls.mockRejectedValueOnce(new Error('Failed to add URLs'))
    const wrapper = await mountExplorer('agent')
    await addSite(wrapper)
    await clickAdd(wrapper)
    expect(toast.error).toHaveBeenCalledWith('Could not add source', { description: 'Failed to add URLs' })
    expect(wrapper.find('.limit').exists()).toBe(false)
  })
})

describe('KnowledgeExplorer: a website still being read', () => {
  const SITE = 'https://shop.example.com'
  const reading = (pages: number, status = 'processing') => ({
    queue_items: [{ id: 7, source: SITE, source_type: 'website', status, created_at: '', pages_learned: pages }],
  })
  const label = (wrapper: Wrapper) => wrapper.find(`[aria-label="${SITE}"] .src__count`).text()

  it('says it is crawling before its first page is stored', async () => {
    kb.getAgentQueueItems.mockResolvedValue(reading(0))
    expect(label(await mountExplorer('agent'))).toBe('Crawling')
  })

  it('counts the pages stored so far, once there are some', async () => {
    kb.getAgentQueueItems.mockResolvedValue(reading(12))
    kb.getKnowledgeByAgent.mockResolvedValue(page([{ id: 5, name: SITE, type: 'website', agents: [], pages: [] }]))
    expect(label(await mountExplorer('agent'))).toBe('Crawling · 12\u00a0pages')
  })

  it('on the organization page too', async () => {
    kb.getOrgQueueItems.mockResolvedValue(reading(1))
    kb.getKnowledgeByOrganization.mockResolvedValue(page([{ id: 5, name: SITE, type: 'website', agents: [], pages: [] }]))
    expect(label(await mountExplorer('org'))).toBe('Crawling · 1\u00a0page')
  })

  it('a source read again says so until its first new page is stored', async () => {
    kb.getAgentQueueItems.mockResolvedValue(reading(0))
    kb.getKnowledgeByAgent.mockResolvedValue(page([{
      id: 5, name: SITE, type: 'website', agents: [], pages: [{ subpage: 'a' }, { subpage: 'b' }],
    }]))
    expect(label(await mountExplorer('agent'))).toBe('Crawling')
  })

  it('goes back to its page count when the crawl is done', async () => {
    kb.getAgentQueueItems.mockResolvedValue(reading(3, 'completed'))
    kb.getKnowledgeByAgent.mockResolvedValue(page([{
      id: 5, name: SITE, type: 'website', agents: [], pages: [{ subpage: 'a' }, { subpage: 'b' }, { subpage: 'c' }],
    }]))
    expect(label(await mountExplorer('agent'))).toBe('3 sub-pages')
  })
})

describe('KnowledgeExplorer: a source read through a Shopify store’s API', () => {
  const STORE = { id: 500, name: 'shopify:teststore.myshopify.com', type: 'api', agents: [], pages: [] }
  const LABEL = 'Your Shopify store (teststore.myshopify.com)'

  it('is called by its store, not its internal key', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STORE]))
    const wrapper = await mountExplorer('org')
    const name = wrapper.find('.src__name')
    expect(name.text()).toBe(LABEL)
    expect(wrapper.text()).not.toContain('shopify:teststore')
  })

  it('while queued, shows its label and is still matched to its queue item', async () => {
    kb.getOrgQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: STORE.name, source_type: 'shopify_store', status: 'processing', created_at: '' }],
    })
    const wrapper = await mountExplorer('org')
    expect(wrapper.find('.src__name').text()).toBe(LABEL)
    expect(wrapper.text()).not.toContain('shopify:teststore')
  })

  it('is found by searching for its store', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STORE, STAGING]))
    const wrapper = await mountExplorer('org')
    await wrapper.find('input[type="search"], .search input, input[placeholder*="Search"]').setValue('shopify store')
    await flushPromises()
    const names = wrapper.findAll('.src__name').map((n) => n.text())
    expect(names).toEqual([LABEL])
  })
})

describe('KnowledgeExplorer: the organization page keeps saying what no agent uses', () => {
  const SUPPORT = { id: AGENT, name: 'support', display_name: 'Support' }
  const notice = (wrapper: Wrapper) => wrapper.find('.coverage')

  beforeEach(() => {
    agents.getOrganizationAgents.mockResolvedValue([SUPPORT])
    kb.linkToAgent.mockResolvedValue({})
  })

  it('a pasted source left unlinked shows the warning, and one click links it', async () => {
    // The Teeckbox case: the crawled site deleted, a hand-written page added unlinked
    const linked = { ...STAGING, agents: [{ id: AGENT, name: 'Support' }] }
    kb.getKnowledgeByOrganization.mockResolvedValueOnce(page([STAGING])).mockResolvedValue(page([linked]))
    const wrapper = await mountExplorer('org')
    expect(notice(wrapper).text()).toContain('Support has no knowledge')
    expect(notice(wrapper).text()).toContain('isn’t linked to an agent')

    await notice(wrapper).find('button').trigger('click')
    await flushPromises()
    expect(kb.linkToAgent).toHaveBeenCalledWith(413, AGENT)
    expect(toast.success).toHaveBeenCalledWith('Support now answers from this source')
    expect(notice(wrapper).exists()).toBe(false)
  })

  it('appears as soon as an add leaves a source unlinked', async () => {
    const wrapper = await mountExplorer('org')
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    await addSite(wrapper)
    await clickAdd(wrapper)
    expect(notice(wrapper).text()).toContain('isn’t linked to an agent')
  })

  it('keeps showing when a link fails', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    kb.linkToAgent.mockRejectedValue(new Error('nope'))
    const wrapper = await mountExplorer('org')
    await notice(wrapper).find('button').trigger('click')
    await flushPromises()
    expect(toast.error).toHaveBeenCalledWith('Some sources could not be linked', expect.anything())
    expect(notice(wrapper).exists()).toBe(true)
  })

  it('does not flag a source whose crawl is still running', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue(page([STAGING]))
    kb.getOrgQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: STAGING.name, source_type: 'website', status: 'processing', created_at: '', agent_id: AGENT }],
    })
    const wrapper = await mountExplorer('org')
    expect(notice(wrapper).exists()).toBe(false)
  })

  it('claims nothing from a partial list', async () => {
    kb.getKnowledgeByOrganization.mockResolvedValue({ knowledge: [STAGING], pagination: { total: 150 } })
    const wrapper = await mountExplorer('org')
    expect(notice(wrapper).exists()).toBe(false)
  })

  it('warns before deleting an agent’s only source', async () => {
    const linked = { ...STAGING, agents: [{ id: AGENT, name: 'Support' }] }
    kb.getKnowledgeByOrganization.mockResolvedValue(page([linked]))
    const wrapper = await mountExplorer('org')
    expect(notice(wrapper).exists()).toBe(false)
    await wrapper.find('.src__del').trigger('click')
    expect(wrapper.find('.confirm__msg').text()).toContain('Support will have no knowledge left and can only give general answers.')
  })
})

describe('KnowledgeExplorer: removing a source from an agent', () => {
  const LINKED = { ...STAGING, agents: [{ id: AGENT, name: 'Support' }] }
  const removeFirst = async (wrapper: Wrapper) => {
    await wrapper.find('.src__del').trigger('click')
    return wrapper.find('.confirm__msg').text()
  }

  it('warns when it is the agent’s last source', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page([LINKED]))
    const message = await removeFirst(await mountExplorer('agent'))
    expect(message).toContain('It stays in your organization’s knowledge.')
    expect(message).toContain('This agent will have no knowledge left and can only give general answers.')
  })

  it('does not warn while the agent has another source', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page([LINKED, { ...LINKED, id: 414, name: 'https://other.example' }]))
    const message = await removeFirst(await mountExplorer('agent'))
    expect(message).not.toContain('no knowledge left')
  })

  it('does not warn while another source is still being learned', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page([LINKED]))
    kb.getAgentQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: 'https://x.com', source_type: 'website', status: 'processing', created_at: '' }],
    })
    const wrapper = await mountExplorer('agent')
    const real = wrapper.findAll('.src__del').at(-1)!
    await real.trigger('click')
    expect(wrapper.find('.confirm__msg').text()).not.toContain('no knowledge left')
  })

  it('still warns while only this same source is being re-learned', async () => {
    kb.getKnowledgeByAgent.mockResolvedValue(page([LINKED]))
    kb.getAgentQueueItems.mockResolvedValue({
      queue_items: [{ id: 9, source: LINKED.name, source_type: 'website', status: 'processing', created_at: '', knowledge_id: LINKED.id }],
    })
    const message = await removeFirst(await mountExplorer('agent'))
    expect(message).toContain('This agent will have no knowledge left')
  })
})
