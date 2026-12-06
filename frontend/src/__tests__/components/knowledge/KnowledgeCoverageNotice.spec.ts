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
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import KnowledgeCoverageNotice from '@/components/knowledge/KnowledgeCoverageNotice.vue'

const SALES = { id: 'a-1', name: 'Sales' }
const SUPPORT = { id: 'a-2', name: 'Support' }
const KB = { id: 391, label: 'Teeckbox knowledge base' }

const mountNotice = (props: Record<string, unknown>) =>
  mount(KnowledgeCoverageNotice, {
    props: { unlinked: [], agents: [SALES], bareAgents: [], linking: false, ...props },
    global: { stubs: { RouterLink: { props: ['to'], template: '<a class="rl" :data-to="JSON.stringify(to)"><slot /></a>' } } },
  })

describe('KnowledgeCoverageNotice', () => {
  it('says nothing when every source reaches an agent and every agent has one', () => {
    expect(mountNotice({}).find('.coverage').exists()).toBe(false)
  })

  it('with one agent, links the unlinked source to it in one click', async () => {
    const wrapper = mountNotice({ unlinked: [KB], bareAgents: [SALES] })
    expect(wrapper.text()).toContain('Sales has no knowledge, so it can only give general answers.')
    expect(wrapper.text()).toContain('“Teeckbox knowledge base” isn’t linked to an agent')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('link')).toEqual([['a-1', [391]]])
  })

  it('with no agent yet, sends you to create one instead of offering a link', () => {
    const wrapper = mountNotice({ unlinked: [KB, { id: 392, label: 'FAQ' }], agents: [] })
    expect(wrapper.text()).toContain('Your first agent will answer from all of them.')
    expect(wrapper.find('select').exists()).toBe(false)
    expect(wrapper.findAll('button')).toHaveLength(0)
    const create = wrapper.find('.rl')
    expect(create.text()).toBe('Create an agent')
    expect(create.attributes('data-to')).toBe('"/ai-agents"')
  })

  it('has no dismiss: it stays until the knowledge is linked', () => {
    const wrapper = mountNotice({ unlinked: [KB] })
    expect(wrapper.findAll('button').map((b) => b.text())).toEqual(['Link to Sales'])
  })

  it('with several agents, gives each source its own choice, starting on the agent with no knowledge', async () => {
    const wrapper = mountNotice({ unlinked: [KB, { id: 392, label: 'FAQ' }], agents: [SALES, SUPPORT], bareAgents: [SUPPORT] })
    expect(wrapper.text()).toContain('2 sources aren’t linked to an agent')
    const rows = wrapper.findAll('.coverage__row')
    expect(rows.map((r) => r.find('.coverage__source').text())).toEqual(['Teeckbox knowledge base', 'FAQ'])
    expect(rows.map((r) => (r.find('select').element as HTMLSelectElement).value)).toEqual(['a-2', 'a-2'])
    await rows[0].find('button').trigger('click')
    expect(wrapper.emitted('link')).toEqual([['a-2', [391]]])
  })

  it('links different sources to different agents', async () => {
    const wrapper = mountNotice({ unlinked: [KB, { id: 392, label: 'FAQ' }], agents: [SALES, SUPPORT] })
    const rows = wrapper.findAll('.coverage__row')
    await rows[0].find('select').setValue('a-1')
    await rows[1].find('select').setValue('a-2')
    await rows[0].find('button').trigger('click')
    await rows[1].find('button').trigger('click')
    expect(wrapper.emitted('link')).toEqual([['a-1', [391]], ['a-2', [392]]])
  })

  it('with several agents and no obvious one, waits for a choice', async () => {
    const wrapper = mountNotice({ unlinked: [KB], agents: [SALES, SUPPORT] })
    expect(wrapper.find('.coverage__row button').attributes('disabled')).toBeDefined()
    await wrapper.find('.coverage__row select').setValue('a-1')
    await wrapper.find('.coverage__row button').trigger('click')
    expect(wrapper.emitted('link')).toEqual([['a-1', [391]]])
  })

  it('keeps a row’s choice when another row is linked away', async () => {
    const faq = { id: 392, label: 'FAQ' }
    const wrapper = mountNotice({ unlinked: [KB, faq], agents: [SALES, SUPPORT] })
    await wrapper.findAll('.coverage__row')[1].find('select').setValue('a-1')
    await wrapper.setProps({ unlinked: [faq] })
    expect((wrapper.find('.coverage__row select').element as HTMLSelectElement).value).toBe('a-1')
  })

  it('shows “Linking…” only on the row being linked', async () => {
    const wrapper = mountNotice({ unlinked: [KB, { id: 392, label: 'FAQ' }], agents: [SALES, SUPPORT], bareAgents: [SUPPORT] })
    await wrapper.findAll('.coverage__row')[1].find('button').trigger('click')
    await wrapper.setProps({ linking: true })
    expect(wrapper.findAll('.coverage__row button').map((b) => b.text())).toEqual(['Link', 'Linking…'])
  })

  it('shows five rows at a time', () => {
    const many = [1, 2, 3, 4, 5, 6, 7].map((id) => ({ id, label: `S${id}` }))
    const wrapper = mountNotice({ unlinked: many, agents: [SALES, SUPPORT] })
    expect(wrapper.findAll('.coverage__row')).toHaveLength(5)
    expect(wrapper.find('.coverage__more').text()).toBe('2 more after these.')
  })

  it('does not link twice while a link is running', async () => {
    const wrapper = mountNotice({ unlinked: [KB], linking: true })
    expect(wrapper.find('button').text()).toBe('Linking…')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('link')).toBeUndefined()
  })

  it('names at most three sources', () => {
    const many = [1, 2, 3, 4, 5].map((id) => ({ id, label: `S${id}` }))
    expect(mountNotice({ unlinked: many }).text()).toContain('“S1”, “S2”, “S3” and 2 more aren’t linked')
  })

  it('with nothing to link, sends each bare agent to its Knowledge tab', () => {
    const wrapper = mountNotice({ agents: [SALES, SUPPORT], bareAgents: [SALES, SUPPORT] })
    expect(wrapper.text()).toContain('Sales and Support have no knowledge, so they can only give general answers.')
    const links = wrapper.findAll('.rl')
    expect(links.map((l) => l.text())).toEqual(['Add knowledge to Sales', 'Add knowledge to Support'])
    expect(JSON.parse(links[0].attributes('data-to')!)).toEqual({ path: '/ai-agents', query: { agent: 'a-1', tab: 'knowledge' } })
  })
})
