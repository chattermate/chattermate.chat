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
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, provide, ref } from 'vue'
import type { ReaderArticle, ReaderHome } from '@/types/helpCenterReader'

const service = vi.hoisted(() => ({ getHome: vi.fn(), getArticle: vi.fn(), getSiteUrl: vi.fn() }))
vi.mock('@/services/helpCenterReader', () => ({ helpCenterReaderService: service }))
const toast = vi.hoisted(() => ({ error: vi.fn() }))
vi.mock('vue-sonner', () => ({ toast }))

import ArticlePicker from '@/components/inbox/ArticlePicker.vue'
import HelpCenterArticleTool from '@/components/inbox/HelpCenterArticleTool.vue'
import { COMPOSER_HANDLE, insertIntoReply, type ComposerHandle } from '@/components/inbox/composerHandle'
import { ARTICLES_CHECK_TTL_MS, forgetHelpCenterArticles, helpCenterHasArticles } from '@/composables/useHelpCenterArticlesAvailable'
import { READER_SEARCH_DELAY_MS } from '@/composables/useHelpCenterReader'

const HOME: ReaderHome = {
  can_ask: false,
  topics: [
    { name: 'Account', color: '#111', articles: [
      { slug: 'reset-password', question: 'How do I reset my password?', excerpt: 'Open Settings.' },
      { slug: 'change-email', question: 'Can I change my email?', excerpt: '' },
    ] },
    { name: 'Billing', color: '#222', articles: [
      { slug: 'invoices', question: 'Where are invoices?', excerpt: 'Under Billing.' },
    ] },
  ],
}

const ARTICLE: ReaderArticle = {
  slug: 'invoices',
  question: 'Where are invoices?',
  category: 'Billing',
  answer_html: '<p>Open <a href="/help-center/a/billing">Billing</a>.</p><ul><li>Pick a month</li><li>Download</li></ul>',
  read_time: '1 min read',
  related: [],
  public_url: null,
}

const mounted: VueWrapper[] = []
const track = <T extends VueWrapper>(wrapper: T) => { mounted.push(wrapper); return wrapper }

beforeEach(() => {
  forgetHelpCenterArticles()
  service.getHome.mockReset().mockResolvedValue(HOME)
  service.getArticle.mockReset().mockResolvedValue(ARTICLE)
  service.getSiteUrl.mockReset().mockResolvedValue(null)
  toast.error.mockReset()
})

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.useRealTimers()
})

const options = (wrapper: VueWrapper) => wrapper.findAll('[role="option"]')

describe('ArticlePicker', () => {
  const mountPicker = (busySlug: string | null = null) =>
    track(mount(ArticlePicker, { props: { busySlug }, attachTo: document.body }))

  it('lists every published article and focuses its search', async () => {
    const wrapper = mountPicker()
    expect(wrapper.find('.empty').text()).toBe('Loading…')
    await flushPromises()
    expect(options(wrapper).map((o) => o.find('.title').text())).toEqual([
      'How do I reset my password?', 'Can I change my email?', 'Where are invoices?'])
    expect(document.activeElement).toBe(wrapper.find('input').element)
    expect(service.getHome).toHaveBeenCalledWith('')
  })

  it('is picked by keyboard: arrows move, Enter picks, Escape closes', async () => {
    const wrapper = mountPicker()
    await flushPromises()
    const search = wrapper.find('input')
    await search.trigger('keydown', { key: 'ArrowDown' })
    await search.trigger('keydown', { key: 'ArrowDown' })
    await search.trigger('keydown', { key: 'ArrowDown' })
    await search.trigger('keydown', { key: 'ArrowUp' })
    expect(options(wrapper)[2].attributes('aria-selected')).toBe('true')
    expect(search.attributes('aria-activedescendant')).toBe('help-article-2')
    await search.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('pick')![0][0]).toMatchObject({ slug: 'invoices' })
    await search.trigger('keydown', { key: 'Escape' })
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('searches as you type', async () => {
    vi.useFakeTimers()
    const wrapper = mountPicker()
    await flushPromises()
    service.getHome.mockResolvedValueOnce({ can_ask: false, topics: [HOME.topics[1]] })
    await wrapper.find('input').setValue('invoice')
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(service.getHome).toHaveBeenLastCalledWith('invoice')
    expect(options(wrapper)).toHaveLength(1)
  })

  it('on Enter during a search, picks the top result of that search once it lands', async () => {
    vi.useFakeTimers()
    const wrapper = mountPicker()
    await flushPromises()
    let answer!: (home: ReaderHome) => void
    service.getHome.mockReturnValueOnce(new Promise((resolve) => { answer = resolve }))
    const search = wrapper.find('input')
    await search.setValue('invoice')
    // The full list is still showing: Enter must not add "How do I reset my password?"
    await search.trigger('keydown', { key: 'Enter' })
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    expect(wrapper.emitted('pick')).toBeUndefined()
    answer({ can_ask: false, topics: [HOME.topics[1]] })
    await flushPromises()
    expect(wrapper.emitted('pick')).toHaveLength(1)
    expect(wrapper.emitted('pick')![0][0]).toMatchObject({ slug: 'invoices' })
  })

  it('drops a waiting Enter once an arrow key moves the highlight', async () => {
    vi.useFakeTimers()
    const wrapper = mountPicker()
    await flushPromises()
    const search = wrapper.find('input')
    await search.setValue('a')
    await search.trigger('keydown', { key: 'Enter' })
    await search.trigger('keydown', { key: 'ArrowDown' })
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.emitted('pick')).toBeUndefined()
  })

  it('says when nothing matches, and when there is nothing yet', async () => {
    vi.useFakeTimers()
    service.getHome.mockResolvedValue({ can_ask: false, topics: [] })
    const wrapper = mountPicker()
    await flushPromises()
    expect(wrapper.find('.empty').text()).toBe('No published articles yet.')
    await wrapper.find('input').setValue('  refund ')
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.find('.empty').text()).toBe('No article matches “refund”.')
    // Enter with nothing to pick does nothing
    await wrapper.find('input').trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('pick')).toBeUndefined()
  })

  it('shows why the articles could not load, and loads them on Try again', async () => {
    service.getHome.mockRejectedValueOnce({ response: { data: { detail: 'Upgrade to use the help center.' } } })
    const wrapper = mountPicker()
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('Upgrade to use the help center.')
    // Escape closes it from Try again too, without reaching the inbox's own Escape
    const outside = vi.fn()
    document.addEventListener('keydown', outside)
    await wrapper.find('.retry').trigger('keydown', { key: 'Escape' })
    document.removeEventListener('keydown', outside)
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(outside).not.toHaveBeenCalled()
    await wrapper.find('.retry').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(options(wrapper)).toHaveLength(3)
  })

  it('says what picking adds: the link while public, the text while team-only', async () => {
    const team = mountPicker()
    await flushPromises()
    expect(team.find('.hint').text()).toBe('Adds the answer as text. Your help center is team-only.')
    service.getSiteUrl.mockResolvedValueOnce('https://help.acme.com')
    const pub = mountPicker()
    await flushPromises()
    expect(pub.find('.hint').text()).toBe('Adds the article’s link.')
    service.getSiteUrl.mockRejectedValueOnce(new Error('offline'))
    const unknown = mountPicker()
    await flushPromises()
    expect(unknown.find('.hint').exists()).toBe(false)
  })

  it('marks the article being added', async () => {
    const wrapper = mountPicker('invoices')
    await flushPromises()
    expect(options(wrapper)[2].find('.adding').text()).toBe('Adding…')
    expect(options(wrapper)[0].attributes('aria-disabled')).toBe('true')
  })
})

/** The tool inside a stand-in composer that provides COMPOSER_HANDLE, as ThreadComposer does. */
function mountTool(initial = '', caret?: number, disabled = false) {
  const text = ref(initial)
  const Host = defineComponent({
    setup() {
      const input = ref<HTMLTextAreaElement | null>(null)
      const handle: ComposerHandle = { text, input, onKeydown: () => () => {} }
      provide(COMPOSER_HANDLE, handle)
      return () => h('div', { class: 'composer' }, [
        h('textarea', {
          ref: input,
          value: text.value,
          onInput: (e: Event) => { text.value = (e.target as HTMLTextAreaElement).value },
        }),
        h(HelpCenterArticleTool, { disabled }),
      ])
    },
  })
  const wrapper = track(mount(Host, { attachTo: document.body }))
  const box = wrapper.find('textarea').element as HTMLTextAreaElement
  box.setSelectionRange(caret ?? initial.length, caret ?? initial.length)
  return { wrapper, text, box }
}

async function pickInvoices(wrapper: VueWrapper) {
  await wrapper.find('button.tool').trigger('click')
  await flushPromises()
  await options(wrapper)[2].trigger('mousedown')
  await flushPromises()
}

describe('HelpCenterArticleTool', () => {
  it('is shown only when the help center has published articles', async () => {
    service.getHome.mockResolvedValue({ can_ask: false, topics: [] })
    const { wrapper } = mountTool()
    await flushPromises()
    expect(wrapper.find('button.tool').exists()).toBe(false)
  })

  it('is hidden when the help center cannot be read (no plan, offline)', async () => {
    service.getHome.mockRejectedValue(new Error('403'))
    const { wrapper } = mountTool()
    await flushPromises()
    expect(wrapper.find('button.tool').exists()).toBe(false)
  })

  it('adds the answer as plain text while the help center is team-only', async () => {
    const { wrapper, text, box } = mountTool()
    await flushPromises()
    await pickInvoices(wrapper)
    expect(service.getArticle).toHaveBeenCalledWith('invoices')
    expect(text.value).toBe('Open Billing.\n\n- Pick a month\n- Download')
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(document.activeElement).toBe(box)
    expect(box.selectionStart).toBe(text.value.length)
  })

  it('adds the title and public link at the caret while the help center is public', async () => {
    service.getArticle.mockResolvedValue({ ...ARTICLE, public_url: 'https://help.acme.com/a/invoices' })
    const { wrapper, text, box } = mountTool('Hi Maya, see: thanks!', 14)
    await flushPromises()
    await pickInvoices(wrapper)
    expect(text.value).toBe('Hi Maya, see: \nWhere are invoices?\nhttps://help.acme.com/a/invoices\nthanks!')
    expect(box.selectionStart).toBe('Hi Maya, see: \nWhere are invoices?\nhttps://help.acme.com/a/invoices'.length)
  })

  it('keeps the draft and the picker when the article fails to load', async () => {
    service.getArticle.mockRejectedValue({ response: { data: { detail: 'Article not found' } } })
    const { wrapper, text } = mountTool('Draft')
    await flushPromises()
    await pickInvoices(wrapper)
    expect(text.value).toBe('Draft')
    expect(toast.error).toHaveBeenCalledWith('Article not found')
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true)
  })

  it('adds nothing once the chat is left while the article loads', async () => {
    let resolve!: (a: ReaderArticle) => void
    service.getArticle.mockReturnValue(new Promise((r) => { resolve = r }))
    const { wrapper, text } = mountTool()
    await flushPromises()
    await wrapper.find('button.tool').trigger('click')
    await flushPromises()
    await options(wrapper)[0].trigger('mousedown')
    // A second pick while the first loads is ignored
    await options(wrapper)[1].trigger('mousedown')
    expect(service.getArticle).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    resolve(ARTICLE)
    await flushPromises()
    expect(text.value).toBe('')
  })

  it('closes on a click outside and on Escape, back in the reply box', async () => {
    const { wrapper, box } = mountTool()
    await flushPromises()
    await wrapper.find('button.tool').trigger('click')
    expect(wrapper.find('button.tool').attributes('aria-expanded')).toBe('true')
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    await wrapper.find('button.tool').trigger('click')
    await flushPromises()
    await wrapper.find('[role="dialog"] input').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(document.activeElement).toBe(box)
  })

  it('is disabled while the reply box is', async () => {
    const { wrapper } = mountTool('', 0, true)
    await flushPromises()
    expect(wrapper.find('button.tool').attributes('disabled')).toBeDefined()
  })
})

describe('helpCenterHasArticles', () => {
  it('asks once for a few minutes, not once per chat', async () => {
    expect(await helpCenterHasArticles(1000)).toBe(true)
    expect(await helpCenterHasArticles(2000)).toBe(true)
    expect(service.getHome).toHaveBeenCalledTimes(1)
    await helpCenterHasArticles(1000 + ARTICLES_CHECK_TTL_MS + 1)
    expect(service.getHome).toHaveBeenCalledTimes(2)
  })

  it('asks again after a failed check instead of hiding the button for minutes', async () => {
    service.getHome.mockRejectedValueOnce(new Error('offline'))
    expect(await helpCenterHasArticles(1000)).toBe(false)
    expect(await helpCenterHasArticles(2000)).toBe(true)
    expect(service.getHome).toHaveBeenCalledTimes(2)
  })
})

describe('insertIntoReply', () => {
  it('replaces the selected text', async () => {
    const box = document.createElement('textarea')
    document.body.appendChild(box)
    box.value = 'Hello OLD there'
    box.setSelectionRange(6, 9)
    const text = ref('Hello OLD there')
    await insertIntoReply({ text, input: ref(box), onKeydown: () => () => {} }, 'NEW')
    expect(text.value).toBe('Hello \nNEW\n there')
    box.remove()
  })

  it('fills an empty reply without a leading line', async () => {
    const text = ref('')
    await insertIntoReply({ text, input: ref(null), onKeydown: () => () => {} }, 'Answer')
    expect(text.value).toBe('Answer')
  })
})
