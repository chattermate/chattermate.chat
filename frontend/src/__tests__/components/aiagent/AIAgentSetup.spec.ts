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
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { getOrganizationAgents, canManageAgents, listDownloaded, setupDownload } = vi.hoisted(() => {
  let finish: () => void = () => {}
  const done = new Promise<void>((resolve) => { finish = resolve })
  return {
    getOrganizationAgents: vi.fn(),
    canManageAgents: vi.fn(),
    listDownloaded: vi.fn(),
    setupDownload: { done, finish },
  }
})

vi.mock('@/services/agent', () => ({ agentService: { getOrganizationAgents } }))
vi.mock('@/services/ai', () => ({ aiService: {} }))
vi.mock('@/utils/permissions', () => ({ permissionChecks: { canManageAgents } }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ replace: vi.fn() }),
}))
vi.mock('@/components/agent/AgentList.vue', () => {
  listDownloaded()
  return { __esModule: true, default: { template: '<div class="agent-list" />' } }
})
vi.mock('@/components/aiagent/onboarding/AIAgentOnboarding.vue', async () => {
  await setupDownload.done
  return { __esModule: true, default: { template: '<div class="setup-screen" />' } }
})

import AIAgentSetup from '@/components/aiagent/AIAgentSetup.vue'

const SPINNER = '[role="status"]'
const LIST = '.agent-list'
const SETUP = '.setup-screen'
const arrive = () => mount(AIAgentSetup, { props: { model: 'openai' } })

describe('AIAgentSetup', () => {
  beforeEach(() => {
    getOrganizationAgents.mockReset()
    canManageAgents.mockReturnValue(true)
  })

  // Keep first: a file's modules are downloaded once, so a later test would
  // find the list already there.
  it('takes a new customer to setup behind a spinner, without downloading the list', async () => {
    getOrganizationAgents.mockResolvedValue([])
    const wrapper = arrive()
    expect(wrapper.find(SPINNER).exists()).toBe(true)

    await flushPromises()
    expect(wrapper.find(SETUP).exists()).toBe(false)
    expect(wrapper.find(SPINNER).exists()).toBe(true)

    setupDownload.finish()
    await vi.waitFor(() => expect(wrapper.find(SETUP).exists()).toBe(true))
    expect(wrapper.find(SPINNER).exists()).toBe(false)
    expect(listDownloaded).not.toHaveBeenCalled()
  })

  it('says so when the agents cannot be loaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getOrganizationAgents.mockRejectedValue(new Error('offline'))
    const wrapper = arrive()
    await flushPromises()
    expect(wrapper.text()).toContain('Failed to load agents')
    expect(wrapper.find(SPINNER).exists()).toBe(false)
  })

  it('says so, instead of spinning forever, when the screen cannot be downloaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    listDownloaded.mockImplementationOnce(() => { throw new Error('Failed to fetch') })
    getOrganizationAgents.mockResolvedValue([{ id: 'a1' }])
    const wrapper = arrive()
    await vi.waitFor(() => expect(wrapper.get('[role="alert"]').text()).toContain('could not load'))
    expect(wrapper.find(SPINNER).exists()).toBe(false)
  })

  it('shows the list to an organization with agents', async () => {
    getOrganizationAgents.mockResolvedValue([{ id: 'a1' }])
    const wrapper = arrive()
    await vi.waitFor(() => expect(wrapper.find(LIST).exists()).toBe(true))
    expect(wrapper.find(SETUP).exists()).toBe(false)
  })

  it('shows the list, not setup, to someone who cannot create agents', async () => {
    canManageAgents.mockReturnValue(false)
    getOrganizationAgents.mockResolvedValue([])
    const wrapper = arrive()
    await vi.waitFor(() => expect(wrapper.find(LIST).exists()).toBe(true))
    expect(wrapper.find(SETUP).exists()).toBe(false)
  })
})
