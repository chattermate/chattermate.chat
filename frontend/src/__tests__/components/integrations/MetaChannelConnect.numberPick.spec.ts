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

// A WhatsApp signup that can be for several numbers (a phone names none, or
// the accounts hold more than one): the customer chooses which, in the dialog.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import type { SignupVariant } from '@/utils/metaSdk'

const variantConnect = vi.hoisted(() => vi.fn())
const VARIANT: SignupVariant = {
  extras: { featureType: 'special' },
  read: () => null,
  connect: variantConnect,
  saved: () => ({ chosen: true }),
}
// What the extension's choice does on mount: nothing, choose its way, or the ordinary one
const extension = vi.hoisted(() => ({ onMount: 'nothing' as 'nothing' | 'choose' | 'ordinary' }))

vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }))
vi.mock('@/services/knowledge', () => import('../../stubs/knowledgeService'))
vi.mock('@/services/agent', () => ({ agentService: { getOrganizationAgents: vi.fn().mockResolvedValue([]) } }))
vi.mock('@/utils/metaSdk', async (original) => ({
  ...(await original<object>()),
  loadMetaSdk: vi.fn().mockResolvedValue(undefined),
}))
vi.mock('@/services/channels', () => ({
  default: {
    getEmbeddedSignupConfig: vi.fn(),
    connectWhatsAppEmbeddedSignup: vi.fn(),
    listMessengerSignupPages: vi.fn(),
    connectMessengerSignup: vi.fn(),
    connectPickedWhatsAppNumber: vi.fn(),
  },
}))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: true,
    moduleImports: { whatsappPhoneAppSignup: 'signup', whatsappPhoneAppSettings: 'settings' },
    enterpriseComponent: (path: string) => defineComponent({
      emits: ['variant'],
      setup: (_, { emit }) => {
        if (path === 'signup' && extension.onMount !== 'nothing') {
          queueMicrotask(() => emit('variant', extension.onMount === 'choose' ? VARIANT : null))
        }
        return () => path === 'signup'
          ? h('button', { class: 'choose', onClick: () => emit('variant', VARIANT) })
          : h('div')
      },
    }),
  }),
}))

import channelsService from '@/services/channels'
import { toast } from 'vue-sonner'
import { SIGNUP_RESULT_KEY, clearPendingSignup } from '@/utils/metaSignupHandoff'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'
import { fakeMetaLogin } from '../../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

const NUMBER = { id: 'acc1', channel_type: 'whatsapp', external_account_id: 'PN1', display_name: 'Shop', is_active: true }

/** A phone or tablet, as the browser reports it */
const onPhone = (phone = true) => vi.stubGlobal('matchMedia', (query: string) => ({ matches: phone && query.includes('coarse'), media: query }))

const open = async (channel: 'whatsapp' | 'messenger' = 'whatsapp', existingAccount?: object) => {
  const wrapper = mount(MetaChannelConnect, { props: { channel, existingAccount: existingAccount as any }, global: { stubs: { 'font-awesome-icon': true } } })
  await flushPromises()
  return wrapper
}

const signUp = async (wrapper: Awaited<ReturnType<typeof open>>) => {
  await wrapper.find('.meta-signup-btn').trigger('click')
  await flushPromises()
}

const CHOICE = { pick_id: 'pick-1', numbers: [
  { id: 'PN1', number: '+1 555 0001', name: 'Shop', account: 'Shop Ltd', status: 'ready', name_in_review: false },
  { id: 'PN2', number: '+966 50 000 0002', name: 'متجر', account: 'Shop Ltd', status: 'connected', name_in_review: true },
  { id: 'PN3', number: '+1 555 0003', name: '', account: 'Other', status: 'not_verified', name_in_review: false },
] }
const severalNumbers = { response: { status: 409, data: { detail: { pick_number: CHOICE } } } }
const picker = (wrapper: Awaited<ReturnType<typeof open>>) => wrapper.find('[data-testid="whatsapp-number-picker"]')

describe('Which number?', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    extension.onMount = 'nothing'
    fakeMetaLogin({ code: 'CODE' })
    onPhone()
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue(
      { enabled: true, app_id: 'APP', config_id: 'CFG', graph_version: 'v21.0', dialog_base: 'https://fb.test' })
    vi.mocked(channelsService.connectWhatsAppEmbeddedSignup).mockRejectedValue(severalNumbers)
    vi.mocked(channelsService.connectPickedWhatsAppNumber).mockResolvedValue(NUMBER as any)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    clearPendingSignup()
    localStorage.removeItem(SIGNUP_RESULT_KEY)
  })

  it('offers each number with its account, and says why some cannot be chosen', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    const rows = picker(wrapper).findAll('button')
    expect(rows).toHaveLength(3)
    expect(rows[0].text()).toContain('Shop · Shop Ltd')
    expect(rows[1].text()).toContain('Choosing it reconnects it')
    expect(rows[1].text()).toContain('still reviewing its display name')
    expect(rows[2].text()).toContain('Not verified with Meta yet')
    expect(rows[2].attributes('disabled')).toBeDefined()
    // Numbers stay left to right; names go their own way (Arabic, Hebrew)
    expect(rows[1].find('.picker-number').attributes('dir')).toBe('ltr')
    expect(rows[1].find('.picker-name').attributes('dir')).toBe('auto')
    expect(wrapper.text()).not.toContain('[object Object]')
  })

  it('connects the number chosen from that signup', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    await picker(wrapper).findAll('button')[0].trigger('click')
    await flushPromises()
    expect(channelsService.connectPickedWhatsAppNumber).toHaveBeenCalledWith({ pick_id: 'pick-1', phone_number_id: 'PN1' })
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it("offers the numbers on the owner's-phone way too", async () => {
    extension.onMount = 'choose'
    variantConnect.mockRejectedValue(severalNumbers)
    const wrapper = await open()
    await signUp(wrapper)
    expect(picker(wrapper).exists()).toBe(true)
  })

  it('says to run the setup again once the choice is kept no longer', async () => {
    vi.mocked(channelsService.connectPickedWhatsAppNumber).mockRejectedValue(
      { response: { status: 400, data: { detail: 'That choice has expired. Run the setup again.' } } })
    const wrapper = await open()
    await signUp(wrapper)
    await picker(wrapper).findAll('button')[0].trigger('click')
    await flushPromises()
    expect(picker(wrapper).exists()).toBe(false)
    expect(wrapper.find('[role="alert"]').text()).toBe('That choice has expired. Run the setup again.')
    expect(wrapper.find('.meta-signup-btn').exists()).toBe(true)
  })

  it('keeps the choice to try again when the connection dropped', async () => {
    vi.mocked(channelsService.connectPickedWhatsAppNumber).mockRejectedValueOnce(new Error('Network Error'))
    const wrapper = await open()
    await signUp(wrapper)
    await picker(wrapper).findAll('button')[0].trigger('click')
    await flushPromises()
    expect(toast.error).toHaveBeenCalledWith('Could not connect that number')
    const row = picker(wrapper).findAll('button')[0]
    expect(row.attributes('disabled')).toBeUndefined()
    await row.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Shop is connected')
  })
})
