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

import ChannelConnectModal from '../../../components/integrations/ChannelConnectModal.vue'
import type { ChannelAccount } from '../../../services/channels'

const { setSlackDmThreads, toast } = vi.hoisted(() => ({
  setSlackDmThreads: vi.fn(),
  toast: { error: vi.fn(), success: vi.fn() },
}))
vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast }))
vi.mock('@/services/channels', () => ({
  default: { setSlackDmThreads, getSlackInstallUrl: () => '/api/v1/channels/slack/install' },
}))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag-1', name: 'support' }]) },
}))

const slack = (overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id: 'acc-1', channel_type: 'slack', external_account_id: 'T1',
  display_name: 'Acme', is_active: true, agent_id: 'ag-1', ...overrides,
})

const mountModal = async (channel: 'slack' | 'email', account: ChannelAccount) => {
  const wrapper = mount(ChannelConnectModal, { props: { channel, existingAccount: account } })
  await flushPromises()
  return wrapper
}

describe('ChannelConnectModal — Slack DM threads', () => {
  beforeEach(() => { setSlackDmThreads.mockReset(); toast.error.mockReset() })

  it('shows the current setting', async () => {
    const wrapper = await mountModal('slack', slack({ dm_threads: true }))
    expect((wrapper.find('#cc-dm-threads').element as HTMLInputElement).checked).toBe(true)
  })

  it('saves on change and tells the parent', async () => {
    setSlackDmThreads.mockResolvedValue(slack({ dm_threads: true }))
    const wrapper = await mountModal('slack', slack({ dm_threads: false }))

    await wrapper.find('#cc-dm-threads').setValue(true)
    await flushPromises()

    expect(setSlackDmThreads).toHaveBeenCalledWith('acc-1', true)
    expect(wrapper.emitted('updated')?.[0]?.[0]).toMatchObject({ dm_threads: true })
  })

  it('puts the box back when the save fails', async () => {
    setSlackDmThreads.mockRejectedValue(new Error('nope'))
    const wrapper = await mountModal('slack', slack({ dm_threads: false }))

    await wrapper.find('#cc-dm-threads').setValue(true)
    await flushPromises()

    expect((wrapper.find('#cc-dm-threads').element as HTMLInputElement).checked).toBe(false)
    expect(toast.error).toHaveBeenCalled()
    expect(wrapper.emitted('updated')).toBeUndefined()
  })

  it('is only offered for Slack', async () => {
    const wrapper = await mountModal('email', slack({ channel_type: 'email' }))
    expect(wrapper.find('#cc-dm-threads').exists()).toBe(false)
  })
})
