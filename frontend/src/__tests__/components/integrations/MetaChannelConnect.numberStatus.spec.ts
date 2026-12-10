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

// Opening a connected WhatsApp number reads what Meta says about it now and
// shows it, so a test number is obvious before replies start failing.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag1', name: 'Bot' }]) },
}))
vi.mock('@/services/channels', () => ({
  default: { getEmbeddedSignupConfig: vi.fn(), refreshNumberStatus: vi.fn() },
}))

import channelsService from '@/services/channels'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'
import type { ChannelAccount } from '@/services/channels'

const number = (overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id: 'acc1', channel_type: 'whatsapp', external_account_id: 'PN1',
  display_name: 'Test Number', is_active: true, agent_id: 'ag1', ...overrides,
})
const TEST_STATUS = {
  state: 'test' as const, test_number: true, details: [],
  headline: 'Test number: can only message up to 5 numbers you add in Meta',
}

const open = async (channel: 'whatsapp' | 'messenger', existing: ChannelAccount) => {
  const wrapper = mount(MetaChannelConnect, {
    props: { channel, existingAccount: existing },
    global: { stubs: { 'font-awesome-icon': true } },
  })
  await flushPromises()
  return wrapper
}

describe('MetaChannelConnect number status', () => {
  beforeEach(() => vi.clearAllMocks())

  it('reads the status again on open and shows it', async () => {
    vi.mocked(channelsService.refreshNumberStatus).mockResolvedValue(number({ number_status: TEST_STATUS }))
    const wrapper = await open('whatsapp', number())
    expect(channelsService.refreshNumberStatus).toHaveBeenCalledWith('acc1')
    expect(wrapper.find('[aria-label="Number status"]').text()).toContain(TEST_STATUS.headline)
  })

  it('keeps the stored status when Meta cannot be read', async () => {
    vi.mocked(channelsService.refreshNumberStatus).mockRejectedValue(new Error('offline'))
    const wrapper = await open('whatsapp', number({ number_status: TEST_STATUS }))
    expect(wrapper.find('[aria-label="Number status"]').text()).toContain(TEST_STATUS.headline)
  })

  it('reads nothing for a Messenger page', async () => {
    await open('messenger', number({ channel_type: 'messenger' }))
    expect(channelsService.refreshNumberStatus).not.toHaveBeenCalled()
  })
})
