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
import ChannelAccountsModal from '../../../components/integrations/ChannelAccountsModal.vue'
import type { ChannelAccount } from '../../../services/channels'

const { disconnectMeta, disconnectEmail } = vi.hoisted(() => ({ disconnectMeta: vi.fn(), disconnectEmail: vi.fn() }))
vi.mock('vue-sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/services/channels', () => ({ default: { disconnectMeta, disconnectEmail } }))
vi.mock('@/services/agent', () => ({
  agentService: {
    getOrganizationAgents: vi.fn().mockResolvedValue([
      { id: 'ag-1', name: 'support', display_name: 'Support Bot' },
      { id: 'ag-2', name: 'sales', display_name: null },
    ]),
  },
}))

const number = (id: string, overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id, channel_type: 'whatsapp', external_account_id: `PN-${id}`,
  display_name: `Number ${id}`, is_active: true, agent_id: 'ag-1', ...overrides,
})

const mountModal = async (accounts: ChannelAccount[], limit: number | null, channel: 'whatsapp' | 'email' = 'whatsapp') => {
  const wrapper = mount(ChannelAccountsModal, {
    props: { channel, accounts, limit },
    global: { stubs: { teleport: true, 'font-awesome-icon': true } },
  })
  await flushPromises()
  return wrapper
}

const addButton = (wrapper: Awaited<ReturnType<typeof mountModal>>, label = 'Add number') =>
  wrapper.findAll('button').find(b => b.text() === label)!

describe('ChannelAccountsModal: WhatsApp numbers', () => {
  beforeEach(() => { disconnectMeta.mockReset() })

  it('lists each number with the agent that answers it', async () => {
    const wrapper = await mountModal([
      number('1', { agent_id: 'ag-1' }),
      number('2', { agent_id: 'ag-2' }),
      number('3', { agent_id: null }),
    ], 5)

    expect(wrapper.find('[data-testid="whatsapp-number-PN-1"]').text()).toContain('Answered by Support Bot')
    expect(wrapper.find('[data-testid="whatsapp-number-PN-2"]').text()).toContain('Answered by sales')
    expect(wrapper.find('[data-testid="whatsapp-number-PN-3"]').text()).toContain("No agent: messages wait in your inbox.")
  })

  it('says which numbers are also on the owner\'s phone, and what is left to do there once disconnected', async () => {
    disconnectMeta.mockResolvedValue(undefined)
    const wrapper = await mountModal([number('1', { phone_app: true }), number('2')], 5)
    expect(wrapper.find('[data-testid="whatsapp-number-PN-1"]').text()).toContain('Answered by Support Bot · Also in the WhatsApp Business app')
    expect(wrapper.find('[data-testid="whatsapp-number-PN-2"]').text()).not.toContain('WhatsApp Business app')

    for (const name of ['Number 1', 'Number 2']) {
      await wrapper.find(`button[aria-label="Disconnect ${name}"]`).trigger('click')
      await wrapper.find('.ca-btn-danger').trigger('click')
      await flushPromises()
    }
    const [first, second] = vi.mocked(toast.success).mock.calls.slice(-2)
    expect((first[1] as { description: string }).description).toContain('WhatsApp Business > Settings > Account > Business Platform')
    expect((second[1] as { description?: string }).description).toBeUndefined()
  })

  it('leads a number without an agent to its agent picker', async () => {
    const unassigned = number('3', { agent_id: null })
    const wrapper = await mountModal([number('1'), unassigned], 5)
    const assign = wrapper.find('button[aria-label="Assign agent Number 3"]')

    expect(wrapper.find('[data-testid="whatsapp-number-PN-3"] .ca-meta').classes()).toContain('warn')
    expect(assign.classes()).toContain('ca-btn-primary')
    await assign.trigger('click')
    expect(wrapper.emitted('manage')![0]).toEqual([unassigned])
    expect(wrapper.find('button[aria-label="Manage Number 1"]').exists()).toBe(true)
  })

  it('flags a number whose access expired', async () => {
    const wrapper = await mountModal([number('1', { needs_reconnect: true })], 2)
    expect(wrapper.text()).toContain('Access expired: reconnect to resume replies')
  })

  it('flags a number Meta won\'t let send, and leads to it', async () => {
    const wrapper = await mountModal([number('1', { send_problem: 'Payment method missing' })], 2)
    const manage = wrapper.find('button[aria-label="Manage Number 1"]')

    expect(wrapper.text()).toContain("Meta is blocking replies: open it for the fix")
    expect(manage.classes()).toContain('ca-btn-primary')
  })

  it('adds a number while the plan has room', async () => {
    const wrapper = await mountModal([number('1')], 2)

    expect(wrapper.find('[data-testid="whatsapp-numbers-usage"]').text()).toBe('1 of 2 numbers on your plan')
    expect(addButton(wrapper).attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).not.toContain('Upgrade for more')
    await addButton(wrapper).trigger('click')
    expect(wrapper.emitted('add')).toHaveLength(1)
  })

  it('offers an upgrade instead once the plan is full', async () => {
    const wrapper = await mountModal([number('1'), number('2')], 2)

    expect(addButton(wrapper).attributes('disabled')).toBeDefined()
    expect(addButton(wrapper).attributes('title')).toBe('Your plan includes 2 WhatsApp numbers.')
    expect(wrapper.find('a.ca-upgrade').attributes('href')).toBe('/settings/subscription')
  })

  it('has no limit to show when the plan sets none', async () => {
    const wrapper = await mountModal([number('1'), number('2')], null)

    expect(wrapper.find('[data-testid="whatsapp-numbers-usage"]').text()).toBe('2 numbers connected')
    expect(addButton(wrapper).attributes('disabled')).toBeUndefined()
  })

  it('opens the connect form for the number being managed', async () => {
    const two = number('2')
    const wrapper = await mountModal([number('1'), two], 5)

    await wrapper.find('[data-testid="whatsapp-number-PN-2"]').findAll('button')
      .find(b => b.text() === 'Manage')!.trigger('click')
    expect(wrapper.emitted('manage')).toEqual([[two]])
  })

  it('disconnects only the confirmed number', async () => {
    disconnectMeta.mockResolvedValue(undefined)
    const one = number('1')
    const wrapper = await mountModal([one, number('2')], 5)
    const row = () => wrapper.find('[data-testid="whatsapp-number-PN-1"]')

    await row().find('button[aria-label="Disconnect Number 1"]').trigger('click')
    expect(disconnectMeta).not.toHaveBeenCalled()
    await row().findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')
    await flushPromises()

    expect(disconnectMeta).toHaveBeenCalledWith('1')
    expect(wrapper.emitted('disconnected')).toEqual([[one]])
  })

  it('backs out of a disconnect', async () => {
    const wrapper = await mountModal([number('1')], 5)
    const row = () => wrapper.find('[data-testid="whatsapp-number-PN-1"]')

    await row().find('button[aria-label="Disconnect Number 1"]').trigger('click')
    await row().findAll('button').find(b => b.text() === 'Cancel')!.trigger('click')

    expect(row().text()).toContain('Manage')
    expect(disconnectMeta).not.toHaveBeenCalled()
  })

  it('keeps the number listed when the disconnect fails', async () => {
    disconnectMeta.mockRejectedValue({ response: { data: { detail: 'Meta said no' } } })
    const wrapper = await mountModal([number('1')], 5)
    const row = () => wrapper.find('[data-testid="whatsapp-number-PN-1"]')

    await row().find('button[aria-label="Disconnect Number 1"]').trigger('click')
    await row().findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')
    await flushPromises()

    const { toast } = await import('vue-sonner')
    expect(toast.error).toHaveBeenCalledWith('Meta said no')
    expect(wrapper.emitted('disconnected')).toBeUndefined()
    expect(row().text()).toContain('Manage')
  })
})

const inbox = (address: string, overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id: address, channel_type: 'email', external_account_id: address, display_name: address,
  is_active: true, agent_id: 'ag-1',
  email: { inbound_mode: 'hosted', state: 'receiving', address_verified: true, send_mode: 'hosted', from_address: address },
  ...overrides,
} as ChannelAccount)

describe('ChannelAccountsModal: email inboxes', () => {
  beforeEach(() => { disconnectEmail.mockReset(); disconnectMeta.mockReset() })

  it('lists each inbox by its address with the agent that answers it', async () => {
    const wrapper = await mountModal([inbox('support@acme.test'), inbox('sales@acme.test', { agent_id: null })], 3, 'email')

    expect(wrapper.text()).toContain('Email inboxes')
    expect(wrapper.find('[data-testid="email-inbox-support@acme.test"]').text()).toContain('Answered by Support Bot')
    expect(wrapper.find('[data-testid="email-inbox-sales@acme.test"]').text()).toContain('No agent: messages wait in your inbox.')
    expect(wrapper.find('button[aria-label="Assign agent sales@acme.test"]').exists()).toBe(true)
  })

  it('leads an inbox no mail has reached yet back to its setup', async () => {
    const waiting = inbox('new@acme.test', {
      email: { inbound_mode: 'hosted', state: 'waiting', address_verified: false, send_mode: 'hosted', from_address: 'new@acme.test' },
    })
    const wrapper = await mountModal([waiting], 3, 'email')
    const finish = wrapper.find('button[aria-label="Finish setup new@acme.test"]')

    expect(wrapper.text()).toContain('No mail yet: finish forwarding to start answering')
    expect(finish.classes()).toContain('ca-btn-primary')
    await finish.trigger('click')
    expect(wrapper.emitted('manage')).toEqual([[waiting]])
  })

  it('points a webhook inbox no mail has reached yet at the webhook, not forwarding', async () => {
    const waiting = inbox('hooks@acme.test', {
      email: { inbound_mode: 'webhook', state: 'waiting', address_verified: false, send_mode: 'hosted', from_address: 'hooks@acme.test' },
    })
    const wrapper = await mountModal([waiting], 3, 'email')

    expect(wrapper.text()).toContain('No mail yet: finish the webhook setup to start answering')
    expect(wrapper.find('button[aria-label="Finish setup hooks@acme.test"]').exists()).toBe(true)
  })

  it('counts inboxes against the plan and adds one while there is room', async () => {
    const wrapper = await mountModal([inbox('support@acme.test')], 3, 'email')

    expect(wrapper.find('[data-testid="email-inboxes-usage"]').text()).toBe('1 of 3 inboxes on your plan')
    await addButton(wrapper, 'Add inbox').trigger('click')
    expect(wrapper.emitted('add')).toHaveLength(1)
  })

  it('offers an upgrade instead once the plan is full', async () => {
    const wrapper = await mountModal([inbox('support@acme.test')], 1, 'email')

    expect(addButton(wrapper, 'Add inbox').attributes('disabled')).toBeDefined()
    expect(addButton(wrapper, 'Add inbox').attributes('title')).toBe('Your plan includes 1 email inbox.')
    expect(wrapper.find('a.ca-upgrade').exists()).toBe(true)
  })

  it('disconnects only the confirmed inbox, through the email route', async () => {
    disconnectEmail.mockResolvedValue(undefined)
    const sales = inbox('sales@acme.test')
    const wrapper = await mountModal([inbox('support@acme.test'), sales], 3, 'email')
    const row = () => wrapper.find('[data-testid="email-inbox-sales@acme.test"]')

    await row().find('button[aria-label="Disconnect sales@acme.test"]').trigger('click')
    await row().findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')
    await flushPromises()

    expect(disconnectEmail).toHaveBeenCalledWith('sales@acme.test')
    expect(disconnectMeta).not.toHaveBeenCalled()
    expect(wrapper.emitted('disconnected')).toEqual([[sales]])
  })
})
