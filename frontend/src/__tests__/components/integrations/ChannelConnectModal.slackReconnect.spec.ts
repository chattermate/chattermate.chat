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
import ChannelConnectModal from '../../../components/integrations/ChannelConnectModal.vue'
import type { ChannelAccount } from '../../../services/channels'

vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/services/channels', () => ({
  default: { getSlackInstallUrl: () => '/api/v1/channels/slack/install' },
}))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag-1', name: 'support' }]) },
}))

const account = (overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id: 'acc-1', channel_type: 'slack', external_account_id: 'T1',
  display_name: 'Acme', is_active: true, agent_id: 'ag-1', ...overrides,
})

const mountModal = async (channel: 'slack' | 'email', existing: ChannelAccount) => {
  const wrapper = mount(ChannelConnectModal, { props: { channel, existingAccount: existing } })
  await flushPromises()
  return wrapper
}

describe('ChannelConnectModal — Slack permissions', () => {
  it('asks a workspace on the old permissions to reconnect, through the Slack install', async () => {
    const wrapper = await mountModal('slack', account({ permissions_outdated: true }))
    const line = wrapper.find('[data-testid="slack-reconnect"]')
    expect(line.text()).toContain("follow the threads it's mentioned in")
    expect(line.find('a').attributes('href')).toBe('/api/v1/channels/slack/install')
    expect(line.find('a').text()).toBe('Reconnect')
  })

  it('says replies have stopped when Slack refuses the connection', async () => {
    const line = (await mountModal('slack', account({ needs_reconnect: true, permissions_outdated: true })))
      .find('[data-testid="slack-reconnect"]')
    expect(line.text()).toContain('Reconnect to resume replies')
    expect(line.find('a').attributes('href')).toBe('/api/v1/channels/slack/install')
  })

  it('says nothing to a workspace that is up to date, or for another channel', async () => {
    expect((await mountModal('slack', account({ permissions_outdated: false })))
      .find('[data-testid="slack-reconnect"]').exists()).toBe(false)
    expect((await mountModal('email', account({ channel_type: 'email', permissions_outdated: true })))
      .find('[data-testid="slack-reconnect"]').exists()).toBe(false)
  })
})
