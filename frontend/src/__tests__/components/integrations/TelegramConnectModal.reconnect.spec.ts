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
import TelegramConnectModal from '../../../components/integrations/TelegramConnectModal.vue'
import type { ChannelAccount } from '../../../services/channels'

vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/services/channels', () => ({ default: {} }))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag-1', name: 'support' }]) },
}))

const mountModal = async (overrides: Partial<ChannelAccount> = {}) => {
  const wrapper = mount(TelegramConnectModal, { props: { existingAccount: {
    id: 'acc-1', channel_type: 'telegram', external_account_id: '1',
    display_name: '@acme_bot', is_active: true, agent_id: 'ag-1', ...overrides,
  } } })
  await flushPromises()
  return wrapper
}

describe('TelegramConnectModal: a bot whose token was refused', () => {
  it('offers to reconnect, which asks for the token again', async () => {
    const wrapper = await mountModal({ needs_reconnect: true })
    const notice = wrapper.find('[data-testid="telegram-reconnect"]')
    expect(notice.text()).toContain('Reconnect to resume replies')
    await notice.find('button').trigger('click')
    expect(wrapper.find('#tg-token').exists()).toBe(true)
  })

  it('says nothing for a working bot', async () => {
    expect((await mountModal()).find('[data-testid="telegram-reconnect"]').exists()).toBe(false)
  })
})
