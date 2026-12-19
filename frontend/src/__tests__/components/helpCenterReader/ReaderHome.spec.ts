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


import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

const getHome = vi.fn()
const ask = vi.fn()
vi.mock('@/services/helpCenterReader', () => ({
  helpCenterReaderService: {
    getHome: (...args: unknown[]) => getHome(...args),
    ask: (...args: unknown[]) => ask(...args),
  },
}))

import ReaderHome from '@/components/helpCenterReader/ReaderHome.vue'
import { READER_SEARCH_DELAY_MS } from '@/composables/useHelpCenterReader'

const TOPICS = [
  {
    name: 'Account',
    color: '#0E8C8C',
    articles: [
      { slug: 'reset-password', question: 'How do I reset my password?', excerpt: 'Use the link.' },
      { slug: 'change-email', question: 'Can I change my email?', excerpt: '' },
    ],
  },
  { name: 'Billing', color: '#7C5CFF', articles: [{ slug: 'invoices', question: 'Where are invoices?', excerpt: 'Settings.' }] },
]

const render = (options: { attachTo?: HTMLElement } = {}) =>
  mount(ReaderHome, { ...options, global: { stubs: { RouterLink: RouterLinkStub } } })

beforeEach(() => {
  getHome.mockReset().mockResolvedValue({ topics: TOPICS, can_ask: true })
  ask.mockReset()
})
afterEach(() => vi.useRealTimers())

describe('ReaderHome', () => {
  it('lists the articles by topic, each a link into the dashboard', async () => {
    const wrapper = render()
    await flushPromises()
    expect(wrapper.findAll('.topic__name').map((h) => h.text())).toEqual(['Account 2 articles', 'Billing 1 article'])
    const links = wrapper.findAllComponents(RouterLinkStub)
    expect(links.map((l) => l.props('to'))).toEqual([
      '/help-center/a/reset-password', '/help-center/a/change-email', '/help-center/a/invoices',
    ])
    expect(links[0].text()).toContain('Use the link.')
  })

  it('searches once typing pauses, and only the latest search counts', async () => {
    const wrapper = render()
    await flushPromises()
    vi.useFakeTimers()
    let answerFirst!: (value: unknown) => void
    getHome.mockReturnValueOnce(new Promise((resolve) => { answerFirst = resolve }))
      .mockResolvedValueOnce({ topics: [TOPICS[1]], can_ask: true })

    await wrapper.find('input[type="search"]').setValue('in')
    await wrapper.find('input[type="search"]').setValue('inv')
    vi.advanceTimersByTime(READER_SEARCH_DELAY_MS)
    expect(getHome).toHaveBeenLastCalledWith('inv')
    expect(getHome).toHaveBeenCalledTimes(2)

    await wrapper.find('input[type="search"]').setValue('invo')
    vi.advanceTimersByTime(READER_SEARCH_DELAY_MS)
    await flushPromises()
    // The slower first search answers last and is ignored
    answerFirst({ topics: TOPICS, can_ask: true })
    await flushPromises()
    expect(wrapper.findAll('.topic__name').map((h) => h.text())).toEqual(['Billing 1 article'])
  })

  it('says when nothing matches, and when nothing is published', async () => {
    getHome.mockResolvedValue({ topics: [], can_ask: false })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('No articles are published yet.')
    vi.useFakeTimers()
    await wrapper.find('input[type="search"]').setValue('zzz')
    vi.advanceTimersByTime(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.text()).toContain('No articles match your search.')
  })

  it('offers Ask AI only when it is on', async () => {
    const on = render()
    await flushPromises()
    expect(on.find('.ask').exists()).toBe(true)

    getHome.mockResolvedValue({ topics: TOPICS, can_ask: false })
    const off = render()
    await flushPromises()
    expect(off.find('.ask').exists()).toBe(false)
  })

  it('jumps to a topic from the list of topics', async () => {
    const wrapper = render({ attachTo: document.body })
    await flushPromises()
    const scrollIntoView = vi.fn()
    const billing = wrapper.find('section[aria-label="Billing"]').element as HTMLElement
    billing.scrollIntoView = scrollIntoView
    const buttons = wrapper.findAll('nav[aria-label="Topics"] button')
    expect(buttons.map((b) => b.attributes('aria-label'))).toEqual(['Account, 2 articles', 'Billing, 1 article'])
    await buttons[1].trigger('click')
    expect(scrollIntoView).toHaveBeenCalledWith(expect.objectContaining({ block: 'start' }))
    wrapper.unmount()
  })

  it('leaves out the list of topics when there is only one', async () => {
    getHome.mockResolvedValue({ topics: [TOPICS[1]], can_ask: false })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('nav[aria-label="Topics"]').exists()).toBe(false)
    expect(wrapper.findAll('.topic')).toHaveLength(1)
  })

  it('says why when the help center cannot be loaded (a plan without it)', async () => {
    getHome.mockRejectedValue({ response: { status: 403, data: { detail: 'Upgrade to use the help center.' } } })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toBe('Upgrade to use the help center.')
  })

  it('does not leave earlier results under the error of a failed search', async () => {
    const wrapper = render()
    await flushPromises()
    getHome.mockRejectedValueOnce({ response: { status: 429, data: { detail: 'Too many requests.' } } })
    vi.useFakeTimers()
    await wrapper.find('input[type="search"]').setValue('billing')
    vi.advanceTimersByTime(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toBe('Too many requests.')
    expect(wrapper.findAll('.topic')).toHaveLength(0)
  })

  it('stops a pending search when the page is left', async () => {
    const wrapper = render()
    await flushPromises()
    vi.useFakeTimers()
    await wrapper.find('input[type="search"]').setValue('inv')
    wrapper.unmount()
    vi.advanceTimersByTime(READER_SEARCH_DELAY_MS)
    expect(getHome).toHaveBeenCalledTimes(1)
  })
})
