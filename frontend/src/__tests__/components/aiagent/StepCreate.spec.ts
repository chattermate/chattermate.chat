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
import type { Agent } from '@/types/agent'

const api = vi.hoisted(() => ({
  getOrganization: vi.fn(), createAgent: vi.fn(), updateAgent: vi.fn(), updateConfig: vi.fn(), getConfig: vi.fn(),
}))
vi.mock('@/services/organization', () => ({ organizationService: { getOrganization: api.getOrganization } }))
vi.mock('@/services/agent', () => ({
  agentService: { createAgent: api.createAgent, updateAgent: api.updateAgent, uploadAgentPhoto: async () => null },
}))
vi.mock('@/services/leadCapture', () => ({
  leadCaptureService: { updateConfig: api.updateConfig, getConfig: api.getConfig },
}))
vi.mock('@/utils/aiConfig', () => ({ ensureAiConfig: async () => true }))

import StepCreate from '@/components/aiagent/onboarding/steps/StepCreate.vue'

const existing = { id: 'agent-1', name: 'Tom', display_name: 'Tom', agent_type: 'sales', instructions: ['Hi'] } as unknown as Agent
let wrapper: VueWrapper

const open = async (existingAgent: Agent | null = null) => {
  wrapper = mount(StepCreate, {
    props: { organizationId: 'org-1', existingAgent },
    global: { stubs: { 'font-awesome-icon': true } },
    attachTo: document.body,
  })
  await flushPromises()
}
const nameField = () => wrapper.find('#onb-agent-name').element as HTMLInputElement
const toggle = () => wrapper.find('[aria-expanded]')
const pressContinue = async () => {
  await wrapper.find('.btn-accent').trigger('click')
  await flushPromises()
}

describe('StepCreate', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ blob: async () => new Blob(['x']) }))
    api.getOrganization.mockReset().mockResolvedValue({ name: 'Pedalco' })
    api.createAgent.mockReset().mockImplementation(async (body) => ({ id: 'new-1', ...body }))
    api.updateAgent.mockReset().mockImplementation(async (id, body) => ({ id, ...body }))
    api.updateConfig.mockReset().mockResolvedValue({})
    api.getConfig.mockReset().mockResolvedValue({ enabled: false, fields: [] })
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => {
    wrapper.unmount()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('creates an agent named after the business with one press of Continue', async () => {
    await open()
    expect(nameField().value).toBe('Pedalco Assistant')
    expect(toggle().attributes('aria-expanded')).toBe('false')

    await pressContinue()

    expect(api.createAgent).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Pedalco Assistant', display_name: 'Pedalco Assistant', agent_type: 'customer_support',
    }))
    expect(wrapper.emitted('created')).toHaveLength(1)
  })

  it('never replaces a name typed while the business was loading', async () => {
    let answer!: (org: { name: string }) => void
    api.getOrganization.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    await open()
    await wrapper.find('#onb-agent-name').setValue('Maja')
    answer({ name: 'Pedalco' })
    await flushPromises()
    expect(nameField().value).toBe('Maja')
  })

  it('asks for a name, with the cursor in it, when none could be suggested', async () => {
    api.getOrganization.mockRejectedValue(new Error('offline'))
    await open()
    await pressContinue()
    expect(wrapper.find('[role="alert"]').text()).toBe('Please give your agent a name.')
    expect(document.activeElement).toBe(nameField())
    expect(api.createAgent).not.toHaveBeenCalled()
  })

  it('keeps what was changed under More options after closing it', async () => {
    await open()
    await toggle().trigger('click')
    expect(toggle().attributes('aria-expanded')).toBe('true')
    await wrapper.find('#onb-instructions').setValue('Be brief.')
    await toggle().trigger('click')
    await pressContinue()
    expect(api.createAgent).toHaveBeenCalledWith(expect.objectContaining({ instructions: ['Be brief.'] }))
  })

  it('shows every field of an agent being changed, and leaves its name alone', async () => {
    await open(existing)
    expect(nameField().value).toBe('Tom')
    expect(toggle().attributes('aria-expanded')).toBe('true')
    expect(api.getOrganization).not.toHaveBeenCalled()
  })
})
