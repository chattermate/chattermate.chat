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
import { computed, defineComponent, h, ref, type Ref } from 'vue'
import type { ReaderArticle, ReaderHome } from '@/types/helpCenterReader'

const service = vi.hoisted(() => ({ getHome: vi.fn(), getArticle: vi.fn(), getSiteUrl: vi.fn() }))
vi.mock('@/services/helpCenterReader', () => ({ helpCenterReaderService: service }))
const toast = vi.hoisted(() => ({ error: vi.fn() }))
vi.mock('vue-sonner', () => ({ toast }))

import HelpCenterPanel from '@/components/inbox/HelpCenterPanel.vue'
import HelpCenterButton from '@/components/inbox/HelpCenterButton.vue'
import { insertIntoReply } from '@/components/inbox/composerHandle'
import { provideInboxHelpCenter, useReplyTarget, type InboxHelpCenter } from '@/components/inbox/inboxHelpCenter'
import { INBOX_MAX_ARTICLES } from '@/composables/useArticleSearch'
import { COPIED_FOR_MS } from '@/composables/useCopyFeedback'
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
  answer_html: '<p>Open <a href="/help-center/a/billing">Billing</a>.</p><ul><li>Pick a month</li><li>Download</li></ul><img src="x" onerror="alert(1)">',
  read_time: '1 min read',
  related: [],
  public_url: null,
}
const ARTICLE_TEXT = 'Open Billing.\n\n- Pick a month\n- Download'

const mounted: VueWrapper[] = []
const track = <T extends VueWrapper>(wrapper: T) => { mounted.push(wrapper); return wrapper }
const clipboard = { writeText: vi.fn() }

beforeEach(() => {
  forgetHelpCenterArticles()
  service.getHome.mockReset().mockResolvedValue(HOME)
  service.getArticle.mockReset().mockResolvedValue(ARTICLE)
  service.getSiteUrl.mockReset().mockResolvedValue(null)
  toast.error.mockReset()
  clipboard.writeText.mockReset().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { value: clipboard, configurable: true })
})

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.useRealTimers()
})

interface Inbox {
  wrapper: VueWrapper
  helpCenter: InboxHelpCenter
  inserted: string[]
  ready: Ref<boolean>
  openDetails: ReturnType<typeof vi.fn>
}

/** The section and the button as the inbox has them: InboxShell provides, a stand-in reply registers. */
function mountInbox({ ready: isReady = true, withReply = true } = {}): Inbox {
  const inserted: string[] = []
  const ready = ref(isReady)
  const openDetails = vi.fn()
  let helpCenter!: InboxHelpCenter
  const Reply = defineComponent({
    setup() {
      useReplyTarget({ ready: computed(() => ready.value), insert: async (text) => { inserted.push(text) } })
      return () => h('div', { class: 'reply' })
    },
  })
  const Host = defineComponent({
    setup() {
      helpCenter = provideInboxHelpCenter(openDetails)
      return () => h('div', [withReply ? h(Reply) : null, h(HelpCenterButton), h(HelpCenterPanel)])
    },
  })
  const wrapper = track(mount(Host, { attachTo: document.body }))
  return { wrapper, helpCenter, inserted, ready, openDetails }
}

const listed = (wrapper: VueWrapper) =>
  wrapper.findAll('[aria-label="Help center articles"] .question').map((q) => q.text())
const button = (wrapper: VueWrapper, label: string) =>
  wrapper.findAll('button').find((b) => b.text() === label)

async function openInvoices(wrapper: VueWrapper) {
  await wrapper.findAll('button.article')[2].trigger('click')
  await flushPromises()
}

describe('HelpCenterPanel', () => {
  it('lists every published article', async () => {
    const { wrapper } = mountInbox()
    await flushPromises()
    expect(listed(wrapper)).toEqual(['How do I reset my password?', 'Can I change my email?', 'Where are invoices?'])
    expect(service.getHome).toHaveBeenCalledWith('')
  })

  it('has no reply box button when the help center has no published articles, or cannot be read', async () => {
    service.getHome.mockResolvedValue({ can_ask: false, topics: [] })
    const empty = mountInbox()
    await flushPromises()
    expect(empty.wrapper.find('[aria-label="Find a help center article"]').exists()).toBe(false)
    forgetHelpCenterArticles()
    service.getHome.mockRejectedValue(new Error('403'))
    const locked = mountInbox()
    await flushPromises()
    expect(locked.wrapper.find('[aria-label="Find a help center article"]').exists()).toBe(false)
  })

  it('searches as you type, and says when nothing matches', async () => {
    vi.useFakeTimers()
    const { wrapper } = mountInbox()
    await flushPromises()
    service.getHome.mockResolvedValueOnce({ can_ask: false, topics: [HOME.topics[1]] })
    await wrapper.find('input[type="search"]').setValue('invoice')
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(service.getHome).toHaveBeenLastCalledWith('invoice')
    expect(listed(wrapper)).toEqual(['Where are invoices?'])
    service.getHome.mockResolvedValueOnce({ can_ask: false, topics: [] })
    await wrapper.find('input[type="search"]').setValue('  refund ')
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.find('.note').text()).toBe('No article matches “refund”.')
  })

  it('lists a page of articles and says how many more a search finds', async () => {
    const many = Array.from({ length: INBOX_MAX_ARTICLES + 3 }, (_, i) => ({ slug: `a-${i}`, question: `Q ${i}`, excerpt: '' }))
    service.getHome.mockResolvedValue({ can_ask: false, topics: [{ name: 'All', color: '#000', articles: many }] })
    const { wrapper } = mountInbox()
    await flushPromises()
    expect(listed(wrapper)).toHaveLength(INBOX_MAX_ARTICLES)
    expect(wrapper.text()).toContain('3 more. Search to find them.')
  })

  it('shows why the articles could not load, and loads them on Try again', async () => {
    const { wrapper } = mountInbox()
    await flushPromises()
    service.getHome.mockRejectedValueOnce({ response: { data: { detail: 'Upgrade to use the help center.' } } })
    vi.useFakeTimers()
    await wrapper.find('input[type="search"]').setValue('x')
    await vi.advanceTimersByTimeAsync(READER_SEARCH_DELAY_MS)
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('Upgrade to use the help center.')
    await wrapper.find('.retry').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(listed(wrapper)).toHaveLength(3)
  })

  it('opens an article to read in full, safely, and goes back to the list', async () => {
    const { wrapper } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    expect(service.getArticle).toHaveBeenCalledWith('invoices')
    expect(wrapper.find('.title').text()).toBe('Where are invoices?')
    // The list item that opened it is gone: focus lands on the article
    expect(document.activeElement).toBe(wrapper.find('.title').element)
    expect(wrapper.find('.meta').text()).toBe('Billing · 1 min read')
    const body = wrapper.find('.article-body')
    expect(body.findAll('li').map((li) => li.text())).toEqual(['Pick a month', 'Download'])
    expect(body.html()).not.toContain('onerror')
    await button(wrapper, '← All articles')!.trigger('click')
    await flushPromises()
    expect(listed(wrapper)).toHaveLength(3)
    expect(document.activeElement).toBe(wrapper.find('input[type="search"]').element)
  })

  it('follows a link to another article inside the panel', async () => {
    const { wrapper } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    service.getArticle.mockResolvedValueOnce({ ...ARTICLE, slug: 'billing', question: 'Billing basics' })
    await wrapper.find('.article-body a').trigger('click', { button: 0 })
    await flushPromises()
    expect(service.getArticle).toHaveBeenLastCalledWith('billing')
    expect(wrapper.find('.title').text()).toBe('Billing basics')
  })

  it('says when the article is gone, and tries again', async () => {
    service.getArticle.mockRejectedValueOnce({ response: { status: 404 } })
    const { wrapper } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    expect(wrapper.find('[role="alert"]').text()).toContain('This article is not published, or it was removed.')
    await button(wrapper, 'Try again')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.title').text()).toBe('Where are invoices?')
  })

  it('adds the answer to the reply as plain text, with no link while the help center is team-only', async () => {
    const { wrapper, inserted } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    expect(button(wrapper, 'Add link')).toBeUndefined()
    await button(wrapper, 'Add to reply')!.trigger('click')
    await flushPromises()
    expect(inserted).toEqual([ARTICLE_TEXT])
    expect(wrapper.findComponent(HelpCenterPanel).emitted('inserted')).toHaveLength(1)
  })

  it('adds the title and public link while the help center is public', async () => {
    service.getArticle.mockResolvedValue({ ...ARTICLE, public_url: 'https://help.acme.com/a/invoices' })
    const { wrapper, inserted } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    await button(wrapper, 'Add link')!.trigger('click')
    await flushPromises()
    expect(inserted).toEqual(['Where are invoices?\nhttps://help.acme.com/a/invoices'])
  })

  it('puts Add to reply on its own row, and Copy text alone below it when there is no link', async () => {
    const team = mountInbox()
    await flushPromises()
    await openInvoices(team.wrapper)
    expect(team.wrapper.findAll('.actions button').map((b) => [b.text(), b.classes('primary') || b.classes('wide')]))
      .toEqual([['Add to reply', true], ['Copy text', true]])
    service.getArticle.mockResolvedValue({ ...ARTICLE, public_url: 'https://help.acme.com/a/invoices' })
    const pub = mountInbox()
    await flushPromises()
    await openInvoices(pub.wrapper)
    expect(pub.wrapper.findAll('.actions button').map((b) => [b.text(), b.classes('primary') || b.classes('wide')]))
      .toEqual([['Add to reply', true], ['Add link', false], ['Copy text', false]])
  })

  it('reads but adds nothing until the agent may reply', async () => {
    service.getArticle.mockResolvedValue({ ...ARTICLE, public_url: 'https://help.acme.com/a/invoices' })
    const { wrapper, inserted, ready } = mountInbox({ ready: false })
    await flushPromises()
    await openInvoices(wrapper)
    expect(button(wrapper, 'Add to reply')!.attributes('disabled')).toBeDefined()
    expect(button(wrapper, 'Add link')!.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Take over the chat to add it to your reply.')
    expect(button(wrapper, 'Copy text')!.attributes('disabled')).toBeUndefined()
    ready.value = true
    await flushPromises()
    expect(button(wrapper, 'Add to reply')!.attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).not.toContain('Take over the chat')
    expect(inserted).toEqual([])
  })

  it('adds nothing with no reply box open', async () => {
    const { wrapper } = mountInbox({ withReply: false })
    await flushPromises()
    await openInvoices(wrapper)
    expect(button(wrapper, 'Add to reply')!.attributes('disabled')).toBeDefined()
  })

  it('copies the text and says so for a moment', async () => {
    vi.useFakeTimers()
    const { wrapper } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    await button(wrapper, 'Copy text')!.trigger('click')
    await flushPromises()
    expect(clipboard.writeText).toHaveBeenCalledWith(ARTICLE_TEXT)
    expect(button(wrapper, 'Copied')).toBeDefined()
    expect(wrapper.find('[aria-live="polite"].sr-only').text()).toBe('Copied to the clipboard')
    await vi.advanceTimersByTimeAsync(COPIED_FOR_MS)
    expect(button(wrapper, 'Copy text')).toBeDefined()
  })

  it('says when the clipboard refuses', async () => {
    clipboard.writeText.mockRejectedValue(new Error('denied'))
    const { wrapper } = mountInbox()
    await flushPromises()
    await openInvoices(wrapper)
    await button(wrapper, 'Copy text')!.trigger('click')
    await flushPromises()
    expect(toast.error).toHaveBeenCalled()
    expect(button(wrapper, 'Copied')).toBeUndefined()
  })
})

describe('HelpCenterButton', () => {
  it('opens the details panel at its Help center tab, back on the list with its search focused', async () => {
    const { wrapper, openDetails, helpCenter } = mountInbox()
    await flushPromises()
    expect(helpCenter.tab.value).toBe('details')
    await openInvoices(wrapper)
    await wrapper.find('[aria-label="Find a help center article"]').trigger('click')
    await flushPromises()
    expect(openDetails).toHaveBeenCalledTimes(1)
    expect(helpCenter.tab.value).toBe('help-center')
    expect(helpCenter.focusRequested.value).toBe(false)
    expect(listed(wrapper)).toHaveLength(3)
    expect(document.activeElement).toBe(wrapper.find('input[type="search"]').element)
  })

  it('is not shown outside the inbox', async () => {
    const wrapper = track(mount(HelpCenterButton))
    await flushPromises()
    expect(wrapper.find('button').exists()).toBe(false)
  })
})

describe('useReplyTarget', () => {
  it('leaves the newer chat’s reply in place when the old one unmounts', async () => {
    let helpCenter!: InboxHelpCenter
    const show = ref<'a' | 'b' | 'both'>('a')
    const targets = { a: { ready: ref(true), insert: vi.fn() }, b: { ready: ref(true), insert: vi.fn() } }
    const Reply = (key: 'a' | 'b') => defineComponent({ setup() { useReplyTarget(targets[key]); return () => h('i') } })
    const A = Reply('a')
    const B = Reply('b')
    const Host = defineComponent({
      setup() {
        helpCenter = provideInboxHelpCenter(() => {})
        return () => h('div', [show.value !== 'b' ? h(A) : null, show.value !== 'a' ? h(B) : null])
      },
    })
    track(mount(Host))
    expect(helpCenter.reply.value).toBe(targets.a)
    show.value = 'both'
    await flushPromises()
    expect(helpCenter.reply.value).toBe(targets.b)
    show.value = 'b'
    await flushPromises()
    expect(helpCenter.reply.value).toBe(targets.b)
    show.value = 'a'
    await flushPromises()
    expect(helpCenter.reply.value).toBe(targets.a)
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

  it('asks again after a failed check instead of hiding the help center for minutes', async () => {
    service.getHome.mockRejectedValueOnce(new Error('offline'))
    expect(await helpCenterHasArticles(1000)).toBe(false)
    expect(await helpCenterHasArticles(2000)).toBe(true)
    expect(service.getHome).toHaveBeenCalledTimes(2)
  })
})

describe('insertIntoReply', () => {
  it('replaces the selected text, on lines of its own, with the caret after it', async () => {
    const box = document.createElement('textarea')
    document.body.appendChild(box)
    box.value = 'Hello OLD there'
    box.setSelectionRange(6, 9)
    const text = ref('Hello OLD there')
    await insertIntoReply({ text, input: ref(box), onKeydown: () => () => {} }, 'NEW')
    expect(text.value).toBe('Hello \nNEW\n there')
    expect(document.activeElement).toBe(box)
    expect(box.selectionStart).toBe('Hello \nNEW'.length)
    box.remove()
  })

  it('fills an empty reply without a leading line', async () => {
    const text = ref('')
    await insertIntoReply({ text, input: ref(null), onKeydown: () => () => {} }, 'Answer')
    expect(text.value).toBe('Answer')
  })
})
