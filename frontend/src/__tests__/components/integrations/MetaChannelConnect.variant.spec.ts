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

// WhatsApp's signup done another way by an extension (a SignupVariant): its
// own popup parameters, its own reading of Meta's messages, its own connect.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import type { SignupMessage, SignupVariant } from '@/utils/metaSdk'

const connect = vi.hoisted(() => vi.fn())
const VARIANT: SignupVariant = {
  extras: { featureType: 'special' },
  read: ({ event, data }: SignupMessage) =>
    event === 'DONE' ? { session: data } : event === 'ERROR' ? { error: 'Not this number' } : null,
  connect,
  saved: () => ({ kept: true }),
}

vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }))
vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('@/services/agent', () => ({ agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([]) } }))
vi.mock('@/utils/metaSdk', async (original) => ({
  ...(await original<object>()),
  loadMetaSdk: vi.fn().mockResolvedValue(undefined),
}))
vi.mock('@/services/channels', () => ({
  default: {
    getEmbeddedSignupConfig: vi.fn().mockResolvedValue({ enabled: true, app_id: 'A', config_id: 'C', graph_version: 'v21.0' }),
    connectWhatsAppEmbeddedSignup: vi.fn(),
  },
}))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: true,
    moduleImports: { whatsappPhoneAppSignup: 'signup', whatsappPhoneAppSettings: 'settings' },
    enterpriseComponent: (path: string) => defineComponent({
      emits: ['variant'],
      setup: (_, { emit }) => () => path === 'signup'
        ? h('div', [h('button', { class: 'choose', onClick: () => emit('variant', VARIANT) }),
                    h('button', { class: 'unchoose', onClick: () => emit('variant', null) })])
        : h('div', { class: 'settings' }),
    }),
  }),
}))

import channelsService from '@/services/channels'
import { toast } from 'vue-sonner'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'

const ACCOUNT = { id: 'acc1', channel_type: 'whatsapp', external_account_id: 'PN1', display_name: 'Shop', is_active: true }
const say = (event: string, data: unknown = {}, origin = 'https://www.facebook.com') =>
  window.dispatchEvent(new MessageEvent('message', { origin, data: JSON.stringify({ type: 'WA_EMBEDDED_SIGNUP', event, data }) }))

/** The popup: says `messages`, then closes with a code or without one. */
const popup = (code: string | null, ...messages: [string, unknown?][]) => {
  const login = vi.fn((callback: (r: unknown) => void, _options?: unknown) => {
    messages.forEach(([event, data]) => say(event, data))
    callback({ authResponse: code ? { code } : undefined })
  })
  ;(window as any).FB = { login }
  return login
}

const open = async (channel: 'whatsapp' | 'messenger' = 'whatsapp', existingAccount?: object) => {
  const wrapper = mount(MetaChannelConnect, { props: { channel, existingAccount: existingAccount as any }, global: { stubs: { 'font-awesome-icon': true } } })
  await flushPromises()
  return wrapper
}

const signUp = async (wrapper: Awaited<ReturnType<typeof open>>) => {
  await wrapper.find('.meta-signup-btn').trigger('click')
  await flushPromises()
}

describe('WhatsApp signup done another way', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    connect.mockResolvedValue(ACCOUNT)
  })
  afterEach(() => { delete (window as any).FB })

  it('asks Meta for it, connects its way, and goes on to the agent', async () => {
    const login = popup('CODE', ['DONE', { waba_id: 'W' }])
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(login.mock.calls[0][1]).toMatchObject({ extras: { setup: {}, featureType: 'special' } })
    expect(connect).toHaveBeenCalledWith('CODE', { waba_id: 'W' }, undefined)
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Shop is connected')
    expect(toast.success).toHaveBeenCalledWith('Connected Shop')
    wrapper.unmount()
  })

  it.each(['.choose', '.unchoose'])('waits to hear how a number on the phone is reconnected (%s)', async choice => {
    popup(null)
    const wrapper = await open('whatsapp', { ...ACCOUNT, phone_app: true, needs_reconnect: true })
    await wrapper.findAll('button').find(b => b.text().includes('Reconnect'))!.trigger('click')
    await flushPromises()
    const disabled = () => wrapper.find('.meta-signup-btn').attributes('disabled')
    expect(disabled()).toBeDefined()
    await wrapper.find(choice).trigger('click')
    expect(disabled()).toBeUndefined()
    wrapper.unmount()
  })

  it('the ordinary way is as it was, also after choosing and unchoosing the other', async () => {
    vi.mocked(channelsService.connectWhatsAppEmbeddedSignup).mockResolvedValue(ACCOUNT as any)
    const login = popup('CODE', ['FINISH', { waba_id: 'W', phone_number_id: 'P' }])
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await wrapper.find('.unchoose').trigger('click')
    await signUp(wrapper)
    expect(login.mock.calls[0][1]).toMatchObject({ extras: { setup: {} } })
    expect(login.mock.calls[0][1]).not.toHaveProperty('extras.featureType')
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', waba_id: 'W', phone_number_id: 'P' })
    expect(connect).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it.each([['with a code', 'CODE'], ['closed', null]])('shows why it could not be done (%s)', async (_, code) => {
    popup(code, ['ERROR'])
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').text()).toBe('Not this number')
    expect(connect).not.toHaveBeenCalled()
    expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('an error is forgotten on the next try', async () => {
    popup(null, ['ERROR'])
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    popup(null)
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').exists()).toBe(false)
    wrapper.unmount()
  })

  it('a popup just closed is not an error', async () => {
    popup(null)
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').exists()).toBe(false)
    wrapper.unmount()
  })

  it("a code without Meta's message leaves the number to the server", async () => {
    popup('CODE', ['SOMETHING_ELSE'])
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(connect).toHaveBeenCalledWith('CODE', null, undefined)
    wrapper.unmount()
  })

  it('never believes another site', async () => {
    const login = vi.fn((callback: (r: unknown) => void) => {
      say('DONE', { waba_id: 'EVIL' }, 'https://evil-facebook.com')
      callback({ authResponse: { code: 'CODE' } })
    })
    ;(window as any).FB = { login }
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    // Its number is never taken: the server reads the signup's own
    expect(connect).toHaveBeenCalledWith('CODE', null, undefined)
    wrapper.unmount()
  })

  it('says what the server refused', async () => {
    popup('CODE', ['DONE', { waba_id: 'W' }])
    connect.mockRejectedValue({ response: { data: { detail: 'We found more than one number.' } } })
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').text()).toBe('We found more than one number.')
    wrapper.unmount()
  })

  it('is only for WhatsApp', async () => {
    const wrapper = await open('messenger')
    expect(wrapper.find('.choose').exists()).toBe(false)
    wrapper.unmount()
  })

  it("a number on the phone's settings show, and no other number's", async () => {
    for (const phone_app of [true, false]) {
      const wrapper = mount(MetaChannelConnect, {
        props: { channel: 'messenger', existingAccount: { ...ACCOUNT, phone_app } as any },
        global: { stubs: { 'font-awesome-icon': true } },
      })
      await flushPromises()
      expect(wrapper.find('.settings').exists()).toBe(phone_app)
      wrapper.unmount()
    }
  })
})
