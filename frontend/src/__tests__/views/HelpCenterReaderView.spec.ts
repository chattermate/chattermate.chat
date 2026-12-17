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
import { defineComponent, h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

const currentUser = vi.hoisted(() => ({ value: null as unknown }))
vi.mock('@/services/user', () => ({ userService: { getCurrentUser: () => currentUser.value } }))

const getSiteUrl = vi.fn()
vi.mock('@/services/helpCenterReader', () => ({
  helpCenterReaderService: { getSiteUrl: (...args: unknown[]) => getSiteUrl(...args) },
}))

import HelpCenterReaderView from '@/views/HelpCenterReaderView.vue'
import { userWithPermissions } from '../fixtures/permissions'

// Stand-ins for the list and the article; the list keeps what was typed in it
const ReaderHome = defineComponent({
  name: 'ReaderHome',
  setup() {
    const typed = ref('')
    return () => h('input', { class: 'home', value: typed.value, onInput: (e: Event) => { typed.value = (e.target as HTMLInputElement).value } })
  },
})
const ReaderArticleView = defineComponent({
  props: { slug: { type: String, required: true } },
  setup: (props) => () => h('div', { class: 'article' }, props.slug),
})

const mountAt = async (path: string) => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/help-center',
        component: HelpCenterReaderView,
        children: [
          { path: '', component: ReaderHome },
          { path: 'a/:slug', component: ReaderArticleView, props: true },
        ],
      },
      { path: '/faq', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  // Mounted the way the app does: the page is the route's own component
  const wrapper = mount({ template: '<RouterView />' }, {
    global: { plugins: [router], stubs: { DashboardLayout: { template: '<div><slot /></div>' } } },
  })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  currentUser.value = userWithPermissions([])
  getSiteUrl.mockReset().mockResolvedValue(null)
})

describe('HelpCenterReaderView', () => {
  it('shows the articles, or the one in the address', async () => {
    expect((await mountAt('/help-center')).wrapper.find('.home').exists()).toBe(true)
    expect((await mountAt('/help-center/a/reset-password')).wrapper.find('.article').text()).toBe('reset-password')
  })

  it('keeps the list as it was while an article is open', async () => {
    const { wrapper, router } = await mountAt('/help-center')
    await wrapper.find('.home').setValue('invoice')
    await router.push('/help-center/a/invoices')
    await flushPromises()
    expect(wrapper.find('.home').exists()).toBe(false)
    await router.push('/help-center')
    await flushPromises()
    expect((wrapper.find('.home').element as HTMLInputElement).value).toBe('invoice')
    // The page stays: the site address is fetched once
    expect(getSiteUrl).toHaveBeenCalledTimes(1)
  })

  it('gives editors the way to the editor and its customization, and no one else', async () => {
    const reader = (await mountAt('/help-center')).wrapper
    expect(reader.find('a[href="/faq"]').exists()).toBe(false)
    expect(reader.find('a[href="/faq?tab=customization"]').exists()).toBe(false)
    currentUser.value = userWithPermissions(['manage_knowledge'])
    const editor = (await mountAt('/help-center')).wrapper
    expect(editor.find('a[href="/faq"]').text()).toBe('Edit articles')
    expect(editor.find('a[href="/faq?tab=customization"]').text()).toBe('Customize')
  })

  it('links the public site only while it is live', async () => {
    expect((await mountAt('/help-center')).wrapper.find('a[target="_blank"]').exists()).toBe(false)
    getSiteUrl.mockResolvedValue('https://help.acme.test')
    const live = (await mountAt('/help-center')).wrapper
    expect(live.find('a[target="_blank"]').attributes('href')).toBe('https://help.acme.test')
  })

  it('works without the link when the address cannot be fetched', async () => {
    getSiteUrl.mockRejectedValue(new Error('offline'))
    const { wrapper } = await mountAt('/help-center')
    expect(wrapper.find('a[target="_blank"]').exists()).toBe(false)
    expect(wrapper.find('.home').exists()).toBe(true)
  })
})
