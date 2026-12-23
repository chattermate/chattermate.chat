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
import { flushPromises, mount } from '@vue/test-utils'

const locked = vi.hoisted(() => new Set<string>())
vi.mock('@/composables/useFeatureLock', () => ({ useFeatureLock: () => ({ isLocked: (gate: string) => locked.has(gate) }) }))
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

const TITLES = { 'follow-ups': 'Suggest follow-up questions', 'answer-media': 'Show images and videos in answers' }

const open = async (answers?: Record<string, unknown>) => {
  const customization = { chat_style: 'CHATBOT', customization_metadata: answers ? { answers, kept: 1 } : null }
  const wrapper = mount(AgentCustomizationView, {
    props: { agent: { id: 'a1', name: 'Support', customization } as never },
    global: { stubs: { 'font-awesome-icon': true }, directives: { tooltip: {} } },
  })
  await flushPromises()
  const box = (title: string) => wrapper.findAll('label.citations-toggle')
    .find((label) => label.text().includes(title))!.get<HTMLInputElement>('input')
  const saved = () => (wrapper.emitted('preview')!.at(-1)![0] as any).customization_metadata
  return { wrapper, box, saved }
}

beforeEach(() => locked.clear())

describe('answer options', () => {
  it('are off until turned on', async () => {
    const { box } = await open()
    for (const title of Object.values(TITLES)) expect(box(title).element.checked).toBe(false)
  })

  it('save one without touching the others', async () => {
    const { box, saved } = await open({ follow_ups: true })
    await box(TITLES['answer-media']).setValue(true)
    expect(saved()).toEqual({ answers: { follow_ups: true, media: true }, kept: 1 })
    await box(TITLES['follow-ups']).setValue(false)
    expect(saved()).toEqual({ answers: { follow_ups: false, media: true }, kept: 1 })
  })

  it.each(Object.entries(TITLES))('%s shows its upgrade card when the plan lacks it', async (gate, title) => {
    locked.add(gate)
    const { wrapper } = await open({ media: true })
    expect(wrapper.get(`[data-testid="${gate}-locked"]`).text()).toContain(title)
    expect(wrapper.findAll('label.citations-toggle').some((label) => label.text().includes(title))).toBe(false)
  })
})
