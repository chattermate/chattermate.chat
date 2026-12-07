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
import { toast } from 'vue-sonner'
import ChannelConnectModal from '../../../components/integrations/ChannelConnectModal.vue'
import type { ChannelAccount } from '../../../services/channels'

const { connectEmail, checkEmailAddressName } = vi.hoisted(() => ({
  connectEmail: vi.fn(), checkEmailAddressName: vi.fn(),
}))
vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/services/channels', () => ({ default: { connectEmail, checkEmailAddressName, getSlackInstallUrl: () => '' } }))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag-1', name: 'support' }]) },
}))

const inbox: ChannelAccount = {
  id: 'acc-1', channel_type: 'email', external_account_id: 'support@acme.test',
  display_name: 'support@acme.test', is_active: true, agent_id: 'ag-1',
}

const mountModal = async (existingAccount: ChannelAccount | null) => {
  const wrapper = mount(ChannelConnectModal, { props: { channel: 'email', existingAccount } })
  await flushPromises()
  return wrapper
}

const buttonNamed = (wrapper: Awaited<ReturnType<typeof mountModal>>, text: string) =>
  wrapper.findAll('button').find(b => b.text() === text)!

describe('ChannelConnectModal — an email inbox keeps its address', () => {
  beforeEach(() => {
    connectEmail.mockReset().mockResolvedValue(inbox)
    checkEmailAddressName.mockReset().mockImplementation(async ({ name }) => ({
      name: name || 'acme', address: `${name || 'acme'}@in.example.chat`, available: true, kept: false, suffixed: false,
    }))
    vi.mocked(toast.success).mockClear()
  })

  it('shows the inbox address read-only when its settings are changed', async () => {
    const wrapper = await mountModal(inbox)
    await buttonNamed(wrapper, 'Reconfigure credentials').trigger('click')
    const address = wrapper.find('#cc-inbound_address')

    expect((address.element as HTMLInputElement).value).toBe('support@acme.test')
    expect(address.attributes('readonly')).toBeDefined()
    expect(wrapper.find('[data-testid="email-address-locked"]').text()).toBe('To answer another address, add an inbox.')
  })

  it('saves the same inbox, never a second one', async () => {
    const wrapper = await mountModal(inbox)
    await buttonNamed(wrapper, 'Reconfigure credentials').trigger('click')
    expect(wrapper.text()).toContain('Change how this inbox receives mail and sends replies.')
    await buttonNamed(wrapper, 'Save').trigger('click')
    await flushPromises()

    expect(connectEmail).toHaveBeenCalledTimes(1)
    expect(connectEmail.mock.calls[0][0].inbound_address).toBe('support@acme.test')
    expect(toast.success).toHaveBeenCalledWith('Saved support@acme.test')
  })

  it('tells the page a new inbox is connected before an agent is picked', async () => {
    const wrapper = await mountModal(null)
    await wrapper.find('#cc-inbound_address').setValue('sales@acme.test')
    await buttonNamed(wrapper, 'Connect').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('updated')).toEqual([[inbox]])
    expect(toast.success).toHaveBeenCalledWith('Connected support@acme.test')
  })

  it('takes any address for a new inbox', async () => {
    const wrapper = await mountModal(null)
    const address = wrapper.find('#cc-inbound_address')

    expect(address.attributes('readonly')).toBeUndefined()
    expect(wrapper.find('[data-testid="email-address-locked"]').exists()).toBe(false)
  })

  describe('the forwarding address name', () => {
    it('sends the name the business typed', async () => {
      const wrapper = await mountModal(null)
      await wrapper.find('#cc-inbound_address').setValue('help@acme.test')
      await wrapper.find('#cc-address-name').setValue('acme-help')
      await buttonNamed(wrapper, 'Connect').trigger('click')
      await flushPromises()

      expect(connectEmail.mock.calls[0][0]).toMatchObject({ inbound_address: 'help@acme.test', address_name: 'acme-help' })
    })

    it('lets the server name it when the offered name is left as it is', async () => {
      const wrapper = await mountModal(null)
      expect((wrapper.find('#cc-address-name').element as HTMLInputElement).value).toBe('acme')
      await wrapper.find('#cc-inbound_address').setValue('help@acme.test')
      await buttonNamed(wrapper, 'Connect').trigger('click')
      await flushPromises()

      expect(connectEmail.mock.calls[0][0].address_name).toBeUndefined()
    })

    it('is not asked for with the webhook, or once the inbox has an address', async () => {
      const wrapper = await mountModal(null)
      await wrapper.find('#cc-address-name').setValue('acme-help')
      await wrapper.find('#cc-email-webhook').setValue(true)
      expect(wrapper.find('#cc-address-name').exists()).toBe(false)
      await wrapper.find('#cc-inbound_address').setValue('help@acme.test')
      await buttonNamed(wrapper, 'Connect').trigger('click')
      await flushPromises()
      expect(connectEmail.mock.calls[0][0].address_name).toBeUndefined()

      const hosted = await mountModal({ ...inbox, email: { inbound_mode: 'hosted', forward_address: 'acme@in.example.chat', hosting_available: true } as any })
      await buttonNamed(hosted, 'Reconfigure credentials').trigger('click')
      expect(hosted.find('[data-testid="email-address-name"]').exists()).toBe(false)
    })
  })
})
