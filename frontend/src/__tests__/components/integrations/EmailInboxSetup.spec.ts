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
import { flushPromises, mount } from '@vue/test-utils'

import EmailInboxSetup from '../../../components/integrations/EmailInboxSetup.vue'
import ChannelConnectModal from '../../../components/integrations/ChannelConnectModal.vue'
import type { ChannelAccount, EmailStatus } from '../../../services/channels'

const { service, toast } = vi.hoisted(() => ({
  service: {
    getEmailStatus: vi.fn(), sendEmailCheck: vi.fn(), setEmailSending: vi.fn(), connectEmail: vi.fn(),
    getSlackInstallUrl: vi.fn(() => ''),
  },
  toast: { error: vi.fn(), success: vi.fn() },
}))
const { plans } = vi.hoisted(() => {
  // The hosted build's plan store; null = a community install with no plans
  const plans = { enterprise: false, currentPlan: null as null | { plan: { max_messages: number | null } } }
  return { plans }
})
vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('@/composables/useEnterpriseFeatures', async () => {
  const { ref } = await import('vue')
  return {
    useEnterpriseFeatures: () => ({
      hasEnterpriseModule: plans.enterprise,
      subscriptionStore: ref({ currentPlan: plans.currentPlan, fetchCurrentPlan: vi.fn() }),
      initializeSubscriptionStore: vi.fn(),
    }),
  }
})
vi.mock('vue-sonner', () => ({ toast }))
vi.mock('@/services/channels', () => ({ default: service }))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag-1', name: 'support' }]) },
}))

const status = (overrides: Partial<EmailStatus> = {}): EmailStatus => ({
  inbound_mode: 'hosted', forward_address: 'acme-k3j9x2m7qp@in.chattermate.chat', webhook_url: null,
  state: 'waiting', address_verified: false, send_mode: 'hosted',
  from_address: 'Acme <acme-k3j9x2m7qp@in.chattermate.chat>', hosting_available: true, ...overrides,
})

const mountPanel = (s: EmailStatus) => mount(EmailInboxSetup, {
  props: { accountId: 'acc-1', address: 'support@acme.com', status: s },
})

describe('EmailInboxSetup', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    Object.values(service).forEach(fn => fn.mockReset())
    toast.error.mockReset()
    toast.success.mockReset()
    plans.enterprise = false
    plans.currentPlan = null
  })
  afterEach(() => vi.useRealTimers())

  it('shows where to forward and the provider steps', () => {
    const wrapper = mountPanel(status())
    expect((wrapper.find('#email-forward-address').element as HTMLInputElement).value)
      .toBe('acme-k3j9x2m7qp@in.chattermate.chat')
    expect(wrapper.find('[data-testid="email-state"]').text()).toContain('Not receiving')
    expect(wrapper.text()).toContain('Forwarding and POP/IMAP')
  })

  it('switches provider steps', async () => {
    const wrapper = mountPanel(status())
    await wrapper.findAll('[role="tab"]')[1].trigger('click')
    expect(wrapper.text()).toContain('Microsoft 365 admin center')
  })

  it('says when Gmail forwarding was confirmed for the user', () => {
    const wrapper = mountPanel(status({ forward_code: { confirm_url: 'https://mail.google.com/mail/vf-x',
                                                        confirmed_at: '2026-12-07T04:30:00Z', provider: 'gmail', received_at: '' } }))
    const panel = wrapper.find('[data-testid="email-forward-code"]')
    expect(panel.text()).toContain('We confirmed')
    expect(panel.find('a').exists()).toBe(false)
  })

  it('offers Gmail\'s confirm link when it could not be confirmed for the user', () => {
    const wrapper = mountPanel(status({ forward_code: { confirm_url: 'https://mail.google.com/mail/vf-x',
                                                        provider: 'gmail', received_at: '' } }))
    const link = wrapper.find('[data-testid="email-forward-code"] a')
    expect(link.attributes('href')).toBe('https://mail.google.com/mail/vf-x')
    expect(link.attributes('target')).toBe('_blank')
  })

  it('shows an unrecognised Gmail confirmation as it came, with only Google links clickable', () => {
    const message = 'Open https://mail.google.com/mail/vf-new to allow it, not https://evil.example/x'
    const wrapper = mountPanel(status({ forward_code: { message, provider: 'gmail', received_at: '' } }))
    const panel = wrapper.find('[data-testid="email-forward-code"]')
    expect(panel.text()).toContain('Follow its steps')
    expect(panel.findAll('a').map(a => a.attributes('href'))).toEqual(['https://mail.google.com/mail/vf-new'])
    expect(panel.text()).toContain('https://evil.example/x')
  })

  it('says Connected only once mail arrives, and drops Gmail\'s confirmation then', () => {
    const code = { confirm_url: 'https://mail.google.com/mail/vf-x', provider: 'gmail', received_at: '' }
    const waiting = mountPanel(status({ forward_code: code }))
    expect(waiting.find('[data-testid="email-state"]').text()).toContain('Not receiving email yet')
    expect(waiting.find('[data-testid="email-forward-code"]').exists()).toBe(true)
    const receiving = mountPanel(status({ state: 'receiving', verified_at: '2026-12-07T05:00:00Z', forward_code: code }))
    expect(receiving.find('[data-testid="email-state"]').text()).toContain('Connected: receiving email')
    expect(receiving.find('[data-testid="email-forward-code"]').exists()).toBe(false)
  })

  it('shows the Gmail confirmation code', () => {
    const wrapper = mountPanel(status({ forward_code: { code: '123456789', provider: 'gmail', received_at: '' } }))
    expect(wrapper.find('[data-testid="email-forward-code"]').text()).toContain('123456789')
  })

  it('shows the webhook URL when there is no hosted address', () => {
    const wrapper = mountPanel(status({ inbound_mode: 'webhook', forward_address: null,
                                        webhook_url: 'https://api.example.com/webhooks/email/x' }))
    expect(wrapper.find('#email-forward-address').exists()).toBe(false)
    expect((wrapper.find('#email-webhook-url').element as HTMLInputElement).value).toContain('/webhooks/email/')
  })

  it('sends a test and watches until mail arrives', async () => {
    service.sendEmailCheck.mockResolvedValue({ sent_to: 'support@acme.com', expires_at: '' })
    service.getEmailStatus.mockResolvedValueOnce(status())
      .mockResolvedValueOnce(status({ state: 'receiving', verified_at: '2026-12-03T10:00:00Z' }))
    const wrapper = mountPanel(status())

    await wrapper.find('.email-btn').trigger('click')
    await flushPromises()
    expect(service.sendEmailCheck).toHaveBeenCalledWith('acc-1')
    expect(wrapper.find('[data-testid="email-state"]').text()).toContain('Waiting for the test')
    expect(wrapper.find('.email-btn').attributes('disabled')).toBeDefined()

    await vi.advanceTimersByTimeAsync(4000)
    await vi.advanceTimersByTimeAsync(4000)
    expect(service.getEmailStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('status')?.at(-1)?.[0]).toMatchObject({ state: 'receiving' })

    await vi.advanceTimersByTimeAsync(20000)
    expect(service.getEmailStatus).toHaveBeenCalledTimes(2)
  })

  it('stops watching when there is a problem to fix', async () => {
    service.sendEmailCheck.mockResolvedValue({ sent_to: 'support@acme.com', expires_at: '' })
    service.getEmailStatus.mockResolvedValue(status({ hint: 'sender_rewritten' }))
    const wrapper = mountPanel(status())
    await wrapper.find('.email-btn').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(12000)
    expect(service.getEmailStatus).toHaveBeenCalledTimes(1)
    await wrapper.setProps({ status: status({ hint: 'sender_rewritten' }) })
    expect(wrapper.find('[role="alert"]').text()).toContain('Forward rule')
  })

  it('keeps watching past a hint that was already showing', async () => {
    service.sendEmailCheck.mockResolvedValue({ sent_to: 'support@acme.com', expires_at: '' })
    const stale = status({ hint: 'sender_rewritten' })
    service.getEmailStatus.mockResolvedValueOnce(stale)
      .mockResolvedValueOnce(status({ state: 'receiving', verified_at: '2026-12-03T10:00:00Z' }))
    const wrapper = mountPanel(stale)
    await wrapper.find('.email-btn').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(8000)
    expect(service.getEmailStatus).toHaveBeenCalledTimes(2)
    expect(toast.success).toHaveBeenCalledWith(expect.stringContaining('Forwarding works'))
  })

  it('says so when the test never arrives', async () => {
    service.sendEmailCheck.mockResolvedValue({ sent_to: 'support@acme.com', expires_at: '' })
    service.getEmailStatus.mockResolvedValue(status())
    const wrapper = mountPanel(status())
    await wrapper.find('.email-btn').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(11 * 60 * 1000)
    expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("hasn't arrived"))
    expect(wrapper.find('[data-testid="email-state"]').text()).toContain('Not receiving')
  })

  it('reports a failed send', async () => {
    service.sendEmailCheck.mockRejectedValue({ response: { data: { detail: 'Too many tests' } } })
    const wrapper = mountPanel(status())
    await wrapper.find('.email-btn').trigger('click')
    await flushPromises()
    expect(toast.error).toHaveBeenCalledWith('Too many tests')
    expect(wrapper.find('.email-btn').attributes('disabled')).toBeUndefined()
  })

  it('says where replies come from', () => {
    const platform = mountPanel(status({ inbound_mode: 'webhook', send_mode: 'platform',
                                         from_address: 'Acme <noreply@chattermate.chat>', reply_to: 'support@acme.com' }))
    expect(platform.find('[data-testid="email-sending"]').text()).toContain('replies going to support@acme.com')
  })

  it('says AI email replies count toward a plan with an allowance', () => {
    plans.enterprise = true
    plans.currentPlan = { plan: { max_messages: 2500 } }
    expect(mountPanel(status()).find('[data-testid="email-replies-counted"]').text())
      .toBe("Each AI email reply uses one of your plan's AI replies, even with your own AI key.")
  })

  it('says nothing about counting where there is no plan', () => {
    expect(mountPanel(status()).find('[data-testid="email-replies-counted"]').exists()).toBe(false)
    plans.enterprise = true
    plans.currentPlan = { plan: { max_messages: null } }
    expect(mountPanel(status()).find('[data-testid="email-replies-counted"]').exists()).toBe(false)
  })

  it('switches back from own SMTP to the default sender', async () => {
    service.setEmailSending.mockResolvedValue({ id: 'acc-1', email: status() })
    const wrapper = mountPanel(status({ send_mode: 'smtp', from_address: 'support@acme.com' }))
    await wrapper.find('.email-link').trigger('click')
    await flushPromises()
    expect(service.setEmailSending).toHaveBeenCalledWith('acc-1', { mode: 'default' })
    expect(wrapper.emitted('status')?.[0]?.[0]).toMatchObject({ send_mode: 'hosted' })
  })
})

describe('ChannelConnectModal — email', () => {
  beforeEach(() => Object.values(service).forEach(fn => fn.mockReset()))

  it('asks only for the address unless own SMTP is chosen', async () => {
    const wrapper = mount(ChannelConnectModal, { props: { channel: 'email' } })
    await flushPromises()
    expect(wrapper.find('#cc-smtp_host').exists()).toBe(false)
    await wrapper.find('#cc-own-smtp').setValue(true)
    expect(wrapper.find('#cc-smtp_host').exists()).toBe(true)
  })

  it('connects without SMTP fields and shows the setup panel', async () => {
    const account: ChannelAccount = {
      id: 'acc-1', channel_type: 'email', external_account_id: 'support@acme.com',
      display_name: 'support@acme.com', is_active: true, agent_id: 'ag-1', email: status(),
    }
    service.connectEmail.mockResolvedValue(account)
    const wrapper = mount(ChannelConnectModal, { props: { channel: 'email' } })
    await flushPromises()
    await wrapper.find('#cc-inbound_address').setValue('support@acme.com')
    await wrapper.find('.cc-btn-primary').trigger('click')
    await flushPromises()
    expect(service.connectEmail).toHaveBeenCalledWith({ inbound_address: 'support@acme.com' })
    expect(wrapper.find('#email-forward-address').exists()).toBe(true)
    expect(wrapper.find('#cc-webhook-url').exists()).toBe(false)
    // Not "connected" until mail comes through forwarding
    expect(wrapper.find('.cc-intro').text()).toContain('is added. Finish forwarding')
  })

  it('connects by webhook when the advanced option is ticked', async () => {
    service.connectEmail.mockResolvedValue({ id: 'acc-1', channel_type: 'email', external_account_id: 'a@b.co',
                                             display_name: 'a@b.co', is_active: true })
    const wrapper = mount(ChannelConnectModal, { props: { channel: 'email' } })
    await flushPromises()
    await wrapper.find('#cc-inbound_address').setValue('a@b.co')
    await wrapper.find('#cc-email-webhook').setValue(true)
    await wrapper.find('.cc-btn-primary').trigger('click')
    expect(service.connectEmail).toHaveBeenCalledWith({ inbound_address: 'a@b.co', inbound_mode: 'webhook' })
  })

  it('moves a webhook inbox to forwarding when the option is unticked', async () => {
    const existing: ChannelAccount = {
      id: 'acc-1', channel_type: 'email', external_account_id: 'a@b.co', display_name: 'a@b.co',
      is_active: true, agent_id: 'ag-1',
      email: status({ inbound_mode: 'webhook', forward_address: null, webhook_url: 'https://x/webhooks/email/1' }),
    }
    service.connectEmail.mockResolvedValue(existing)
    const wrapper = mount(ChannelConnectModal, { props: { channel: 'email', existingAccount: existing } })
    await flushPromises()
    await wrapper.findAll('.cc-btn-secondary').find(b => b.text().includes('Reconfigure'))!.trigger('click')
    expect((wrapper.find('#cc-email-webhook').element as HTMLInputElement).checked).toBe(true)
    await wrapper.find('#cc-inbound_address').setValue('a@b.co')
    await wrapper.find('#cc-email-webhook').setValue(false)
    await wrapper.find('.cc-btn-primary').trigger('click')
    expect(service.connectEmail).toHaveBeenCalledWith({ inbound_address: 'a@b.co', inbound_mode: 'hosted' })
  })

  it('offers no switch where the server has no forwarding addresses', async () => {
    const existing: ChannelAccount = {
      id: 'acc-1', channel_type: 'email', external_account_id: 'a@b.co', display_name: 'a@b.co',
      is_active: true, agent_id: 'ag-1',
      email: status({ inbound_mode: 'webhook', forward_address: null, hosting_available: false,
                      webhook_url: 'https://x/webhooks/email/1' }),
    }
    const wrapper = mount(ChannelConnectModal, { props: { channel: 'email', existingAccount: existing } })
    await flushPromises()
    await wrapper.findAll('.cc-btn-secondary').find(b => b.text().includes('Reconfigure'))!.trigger('click')
    expect(wrapper.find('#cc-email-webhook').exists()).toBe(false)
  })
})
