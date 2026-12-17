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
import { flushPromises, mount } from '@vue/test-utils'

const query: Record<string, unknown> = {}
vi.mock('vue-router', () => ({ useRoute: () => ({ query }) }))

const getOpenLink = vi.fn()
vi.mock('@/services/faq', () => ({
  faqService: { getOpenLink: (...args: unknown[]) => getOpenLink(...args) },
}))

import HelpCenterOpenView from '@/views/HelpCenterOpenView.vue'

const HC = '6c534653-0000-4000-8000-000000000001'
const replace = vi.fn()

function mountView() {
  return mount(HelpCenterOpenView, {
    global: { stubs: { BrandMark: true, 'router-link': { template: '<a><slot /></a>' } } },
  })
}

beforeEach(() => {
  Object.keys(query).forEach((key) => delete query[key])
  vi.stubGlobal('location', { ...window.location, replace })
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe('HelpCenterOpenView', () => {
  it('swaps the session for a sign-in link and replaces this page with it', async () => {
    Object.assign(query, { hc: HC, return_to: '/a/reset-password' })
    getOpenLink.mockResolvedValue('https://acme.help.example/access/jwt?token=t')
    mountView()
    await flushPromises()
    expect(getOpenLink).toHaveBeenCalledWith({ helpCenterId: HC, returnTo: '/a/reset-password' })
    expect(replace).toHaveBeenCalledWith('https://acme.help.example/access/jwt?token=t')
  })

  it('says why when the server refuses, and can try again', async () => {
    Object.assign(query, { hc: HC })
    getOpenLink.mockRejectedValueOnce(new Error('This help center belongs to another workspace.'))
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('another workspace')
    expect(replace).not.toHaveBeenCalled()

    getOpenLink.mockResolvedValueOnce('https://acme.help.example/')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(replace).toHaveBeenCalledWith('https://acme.help.example/')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('asks for nothing when the link names no help center', async () => {
    Object.assign(query, { hc: 'not-an-id', return_to: '/a/x' })
    const wrapper = mountView()
    await flushPromises()
    expect(getOpenLink).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain("This link isn't complete")
  })
})
