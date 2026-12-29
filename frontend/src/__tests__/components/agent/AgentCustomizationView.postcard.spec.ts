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

import { describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('webfontloader', () => ({ default: { load: vi.fn() } }))
vi.mock('@/config/api', async (orig) => ({ ...(await orig<object>()), getGoogleFontsApiKey: () => '' }))
vi.mock('@/composables/useEnterpriseFeatures', async () => {
  const { ref } = await import('vue')
  return {
    useEnterpriseFeatures: () => ({
      hasEnterpriseModule: false,
      enterpriseComponent: () => ({ render: () => null }),
      moduleImports: {},
      subscriptionStore: ref({ availablePlans: [] }),
      initializeSubscriptionStore: vi.fn(async () => undefined),
    }),
  }
})

import AgentCustomizationView from '@/components/agent/AgentCustomizationView.vue'

import { POSTCARD_WINDOW } from '@/webclient/postcard-style'

const COLORS = { chat_background_color: '#101010', chat_text_color: '#FAFAFA', accent_color: '#AA3377' }

const open = async () => {
  const wrapper = mount(AgentCustomizationView, {
    props: { agent: { id: 'a1', name: 'Ada', customization: { chat_style: 'CHATBOT', ...COLORS } } as never },
    global: { stubs: { 'font-awesome-icon': true }, directives: { tooltip: {} } },
  })
  await flushPromises()
  return wrapper
}
const last = (wrapper: Awaited<ReturnType<typeof open>>, event: string) => wrapper.emitted(event)!.at(-1)![0]

describe('AgentCustomizationView Postcard style', () => {
  it('can be picked, keeps the colors, and is previewed at its own size', async () => {
    const wrapper = await open()
    const card = wrapper.findAll('.chat-style-card').find((one) => one.text().includes('Postcard'))!
    await card.trigger('click')
    await flushPromises()

    expect(card.classes()).toContain('active')
    expect(last(wrapper, 'preview')).toMatchObject({ chat_style: 'POSTCARD', ...COLORS })
    expect(last(wrapper, 'launcher-preview')).toMatchObject({
      windowWidth: POSTCARD_WINDOW.width, windowHeight: POSTCARD_WINDOW.height,
    })
  })
})
