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


import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

const push = vi.fn()
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

const getArticle = vi.fn()
vi.mock('@/services/helpCenterReader', () => ({
  helpCenterReaderService: { getArticle: (...args: unknown[]) => getArticle(...args) },
}))

import ReaderArticleView from '@/components/helpCenterReader/ReaderArticleView.vue'

const ARTICLE = {
  slug: 'reset-password',
  question: 'How do I reset my password?',
  category: 'Account',
  answer_html: '<p>See <a href="/help-center/a/billing">billing</a> or <a href="https://example.com">our site</a>.</p><script>alert(1)</script>',
  read_time: '1 min read',
  related: [{ slug: 'change-email', question: 'Can I change my email?' }],
}

const render = (slug = 'reset-password') => mount(ReaderArticleView, {
  props: { slug },
  attachTo: document.body,
  global: { stubs: { RouterLink: RouterLinkStub } },
})

beforeEach(() => {
  push.mockReset()
  getArticle.mockReset().mockResolvedValue(ARTICLE)
})

describe('ReaderArticleView', () => {
  it('shows the article, made safe, with related articles', async () => {
    const wrapper = render()
    await flushPromises()
    expect(getArticle).toHaveBeenCalledWith('reset-password')
    expect(wrapper.find('h2').text()).toBe('How do I reset my password?')
    expect(wrapper.find('.reader-article__meta').text()).toContain('Account')
    expect(wrapper.find('.reader-article__body').html()).not.toContain('<script')
    const links = wrapper.findAllComponents(RouterLinkStub).map((l) => l.props('to'))
    expect(links).toEqual(['/help-center', '/help-center/a/change-email'])
    wrapper.unmount()
  })

  it('opens a link to another article in the dashboard', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('a[href="/help-center/a/billing"]').trigger('click', { button: 0 })
    expect(push).toHaveBeenCalledWith('/help-center/a/billing')
    // Outside links are left alone (jsdom cannot follow them, so stop it after)
    const stopNavigation = (event: Event) => event.preventDefault()
    document.addEventListener('click', stopNavigation)
    await wrapper.find('a[href="https://example.com"]').trigger('click', { button: 0 })
    document.removeEventListener('click', stopNavigation)
    expect(push).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('leaves a modified click to the browser (new tab)', async () => {
    const wrapper = render()
    await flushPromises()
    const stopNavigation = (event: Event) => event.preventDefault()
    document.addEventListener('click', stopNavigation)
    await wrapper.find('a[href="/help-center/a/billing"]').trigger('click', { button: 0, metaKey: true })
    document.removeEventListener('click', stopNavigation)
    expect(push).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('loads the next article when the address changes, ignoring a late answer for the last one', async () => {
    let answerFirst!: (value: unknown) => void
    getArticle.mockReturnValueOnce(new Promise((resolve) => { answerFirst = resolve }))
      .mockResolvedValueOnce({ ...ARTICLE, slug: 'change-email', question: 'Can I change my email?' })
    const wrapper = render()
    await wrapper.setProps({ slug: 'change-email' })
    await flushPromises()
    answerFirst(ARTICLE)
    await flushPromises()
    expect(wrapper.find('h2').text()).toBe('Can I change my email?')
    wrapper.unmount()
  })

  it('says so when the article is not published', async () => {
    getArticle.mockRejectedValue({ response: { status: 404, data: { detail: 'Article not found' } } })
    const wrapper = render('draft')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toBe('This article is not published, or it was removed.')
    expect(wrapper.find('h2').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows the reason for any other failure', async () => {
    getArticle.mockRejectedValue({ response: { status: 403, data: { detail: 'Upgrade to use the help center.' } } })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toBe('Upgrade to use the help center.')
    wrapper.unmount()
  })
})
