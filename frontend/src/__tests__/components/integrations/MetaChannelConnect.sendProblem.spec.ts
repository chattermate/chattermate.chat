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

// A number Meta connected but would not register for sending must not look
// healthy: every reply from it fails.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }))
vi.mock('@/services/agent', () => ({
  agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([{ id: 'ag1', name: 'Bot' }]) },
}))
vi.mock('@/services/channels', () => ({
  default: {
    getEmbeddedSignupConfig: vi.fn(),
    connectWhatsApp: vi.fn(),
    connectWhatsAppEmbeddedSignup: vi.fn(),
  },
}))
vi.mock('@/utils/metaSdk', async (original) => ({
  ...(await original<object>()),
  loadMetaSdk: vi.fn().mockResolvedValue(undefined),
  parseSignupMessage: (event: MessageEvent) => event.data,
}))

import { toast } from 'vue-sonner'
import channelsService from '@/services/channels'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'
import type { ChannelAccount, SendProblemAdvice } from '@/services/channels'

// As the backend sends it (whatsapp_send_problems): PIN mismatch → reset, reconnect
const pinAdvice = (overrides: Partial<SendProblemAdvice> = {}): SendProblemAdvice => ({
  code: '133005',
  title: "The number's two-step verification PIN doesn't match",
  meta_side: 'This is a setting in your Meta account, not a ChatterMate issue.',
  meta_message: 'Two step verification PIN Mismatch',
  steps: ['Open WhatsApp Manager and go to Phone numbers.', 'In ChatterMate, reconnect the number from Settings, Integrations, and choose the same number.'],
  notes: [],
  action_label: 'Open WhatsApp Manager',
  action_url: 'https://business.facebook.com/wa/manage/home/',
  help_url: 'https://docs.chattermate.chat/features/channels/whatsapp-replies-not-delivered',
  reconnect: true,
  ...overrides,
})

const blocked = (advice = pinAdvice()): Partial<ChannelAccount> =>
  ({ send_problem: advice.meta_message, send_problem_advice: advice })

const number = (overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id: 'acc1', channel_type: 'whatsapp', external_account_id: 'PN1',
  display_name: 'Acme (+27 76)', is_active: true, ...overrides,
})

const signUp = async (connected: ChannelAccount) => {
  vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue(
    { enabled: true, app_id: 'APP1', config_id: 'CFG1', graph_version: 'v21.0' } as any)
  vi.mocked(channelsService.connectWhatsAppEmbeddedSignup).mockResolvedValue(connected)
  ;(window as any).FB = {
    login: (callback: (r: unknown) => void) => {
      window.dispatchEvent(new MessageEvent('message', { data: { waba_id: 'W1', phone_number_id: 'PN1' } }))
      callback({ authResponse: { code: 'es-code' } })
    },
  }
  const wrapper = mount(MetaChannelConnect, {
    props: { channel: 'whatsapp' },
    global: { stubs: { 'font-awesome-icon': true } },
  })
  await flushPromises()
  await wrapper.find('.meta-signup-btn').trigger('click')
  await flushPromises()
  return wrapper
}

describe('MetaChannelConnect registration failure', () => {
  beforeEach(() => vi.clearAllMocks())
  afterEach(() => { delete (window as any).FB })

  it('signup warns instead of reporting success, and shows Meta\'s reason', async () => {
    const wrapper = await signUp(number(blocked()))

    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.warning).toHaveBeenCalledWith(
      'Connected Acme (+27 76), but Meta is blocking replies from it. See the fix below.')
    const guide = wrapper.find('.spg')
    expect(guide.text()).toContain('Two step verification PIN Mismatch')
    expect(guide.text()).toContain('This is a setting in your Meta account, not a ChatterMate issue.')
    expect(guide.findAll('ol li')).toHaveLength(2)
    expect(guide.find('a.spg-link').attributes('href')).toBe(pinAdvice().help_url)
  })

  it('a registered number connects as before', async () => {
    const wrapper = await signUp(number())

    expect(toast.success).toHaveBeenCalledWith('Connected Acme (+27 76)')
    expect(toast.warning).not.toHaveBeenCalled()
    expect(wrapper.find('.meta-reconnect').exists()).toBe(false)
    expect(wrapper.find('.spg').exists()).toBe(false)
  })

  it('managing an unregistered number shows the warning and offers reconnect', async () => {
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue(
      { enabled: true, app_id: 'APP1', config_id: 'CFG1', graph_version: 'v21.0' } as any)
    const wrapper = mount(MetaChannelConnect, {
      props: { channel: 'whatsapp', existingAccount: number(blocked()) },
      global: { stubs: { 'font-awesome-icon': true } },
    })
    await flushPromises()

    expect(wrapper.find('.spg').text()).toContain('PIN Mismatch')
    await wrapper.find('.spg button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.meta-signup-btn').exists()).toBe(true)
  })

  it('an expired token wins over a registration failure: one warning, not two', async () => {
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue({ enabled: false } as any)
    const wrapper = mount(MetaChannelConnect, {
      props: {
        channel: 'whatsapp',
        existingAccount: number({ needs_reconnect: true, ...blocked() }),
      },
      global: { stubs: { 'font-awesome-icon': true } },
    })
    await flushPromises()

    expect(wrapper.findAll('.meta-reconnect')).toHaveLength(1)
    expect(wrapper.find('.meta-reconnect').text()).toContain('stopped accepting')
    expect(wrapper.find('.spg').exists()).toBe(false)
  })

  it('a payment problem is fixed in Meta, so it offers Meta billing, not a reconnect', async () => {
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue({ enabled: false } as any)
    const advice = pinAdvice({
      code: '141006', title: 'Meta needs a payment method on your WhatsApp account',
      meta_message: 'There is an error with the payment method.', reconnect: false,
      notes: ['Meta can take a few hours, up to about a day, to unblock the number.'],
      action_label: 'Open Meta billing', action_url: 'https://business.facebook.com/billing_hub/accounts',
    })
    const wrapper = mount(MetaChannelConnect, {
      props: { channel: 'whatsapp', existingAccount: number(blocked(advice)) },
      global: { stubs: { 'font-awesome-icon': true } },
    })
    await flushPromises()

    const guide = wrapper.find('.spg')
    expect(guide.find('button').exists()).toBe(false)
    expect(guide.find('a.spg-btn-primary').attributes('href')).toBe(advice.action_url)
    expect(guide.text()).toContain('up to about a day')
  })
})
