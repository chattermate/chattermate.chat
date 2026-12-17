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
// One-click connect our server finishes: the dialog registers the login as
// Meta's window opens, says when it is finishing the connection, and shows how
// it ended, though the window never reached the page or the page was reloaded
// or closed and opened again meanwhile.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import type { SignupVariant } from '@/utils/metaSdk'

const VARIANT: SignupVariant = {
  name: 'phone_app',
  extras: { featureType: 'special' },
  read: () => null,
  connect: vi.fn(),
  saved: () => ({ imports: { chats: true, contacts: false } }),
  steps: (onPhone) => ['Link the special app.', `Then ${onPhone ? 'tap' : 'click'} Next.`],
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
    getEmbeddedSignupConfig: vi.fn(),
    connectWhatsAppEmbeddedSignup: vi.fn(),
    listMessengerSignupPages: vi.fn(),
    connectMessengerSignup: vi.fn(),
    startMetaSignup: vi.fn(),
    metaSignupStatus: vi.fn(),
    tellMetaSignup: vi.fn(),
    deliverMetaSignup: vi.fn(),
    latestMetaSignup: vi.fn(),
    forgetMetaSignup: vi.fn(),
    refreshNumberStatus: vi.fn(async (id: string) => ({ id, channel_type: 'whatsapp', external_account_id: 'PN1' })),
  },
}))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: true,
    moduleImports: { whatsappPhoneAppSignup: 'signup', whatsappPhoneAppSettings: 'settings' },
    enterpriseComponent: (path: string) => defineComponent({
      emits: ['variant'],
      setup: (_, { emit }) => () => path === 'signup'
        ? h('button', { class: 'choose', onClick: () => emit('variant', VARIANT) })
        : h('div'),
    }),
  }),
}))

import { toast } from 'vue-sonner'
import channelsService from '@/services/channels'
import { SERVER_POLL_MS } from '@/composables/useSignupHandoff'
import { clearPendingSignup, pendingSignup } from '@/utils/metaSignupHandoff'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'
import { answerLogin, fakeMetaLogin } from '../../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

const CALLBACK = `${window.location.origin}/meta-oauth-callback.html`
const NUMBER = { id: 'acc1', channel_type: 'whatsapp', external_account_id: 'PN1', display_name: 'Shop', is_active: true }
const PAGE_ACCOUNT = { id: 'acc2', channel_type: 'messenger', external_account_id: 'P1', display_name: 'Tea Page', is_active: true }

const onPhone = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('coarse'), media: query }))

const open = async (channel: 'whatsapp' | 'messenger' = 'whatsapp', existingAccount?: object) => {
  const wrapper = mount(MetaChannelConnect, { props: { channel, existingAccount: existingAccount as any }, global: { stubs: { 'font-awesome-icon': true } } })
  await flushPromises()
  return wrapper
}

const signUp = async (wrapper: Awaited<ReturnType<typeof open>>) => {
  await wrapper.find('.meta-signup-btn').trigger('click')
  await flushPromises()
}

const button = (wrapper: Awaited<ReturnType<typeof open>>) => wrapper.find('.meta-signup-btn')
/** The connecting screen, while Meta's window is open or the login is being finished */
const progress = (wrapper: Awaited<ReturnType<typeof open>>) => wrapper.find('.signup-progress')

const backInView = async () => {
  document.dispatchEvent(new Event('visibilitychange'))
  await flushPromises()
}

describe('One-click connect our server finishes', () => {
  let login: ReturnType<typeof fakeMetaLogin>
  const state = () => login.urls[0].searchParams.get('state')!

  beforeEach(() => {
    vi.clearAllMocks()
    clearPendingSignup()
    login = fakeMetaLogin({ hold: true })
    onPhone()
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue(
      { enabled: true, app_id: 'APP', config_id: 'CFG', graph_version: 'v21.0', dialog_base: 'https://fb.test' })
    vi.mocked(channelsService.startMetaSignup).mockResolvedValue(undefined)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'waiting' })
    vi.mocked(channelsService.latestMetaSignup).mockResolvedValue(null)
    vi.mocked(channelsService.deliverMetaSignup).mockResolvedValue(undefined)
    vi.mocked(channelsService.forgetMetaSignup).mockResolvedValue(undefined)
    vi.mocked(channelsService.tellMetaSignup).mockResolvedValue(undefined)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('registers the login as Meta\'s window opens', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    expect(channelsService.startMetaSignup).toHaveBeenCalledWith(state(), expect.objectContaining({
      channel: 'whatsapp', redirect_uri: CALLBACK, account_id: null,
    }))
    expect(progress(wrapper).text()).toContain('Waiting for Facebook')
  })

  it('shows a connecting screen in place of the form, whose Back returns to it', async () => {
    const wrapper = await open()
    expect(progress(wrapper).exists()).toBe(false)
    expect(wrapper.find('.signup-steps__title').text()).toBe('How it works')
    await signUp(wrapper)
    expect(progress(wrapper).text()).toContain("Follow these steps in Facebook's window.")
    expect(wrapper.find('.meta-signup-start').attributes('style')).toContain('display: none')

    await wrapper.find('.meta-signup-back').trigger('click')
    expect(progress(wrapper).exists()).toBe(false)
    expect(wrapper.find('.meta-signup-start').attributes('style') ?? '').not.toContain('display: none')
    expect(button(wrapper).attributes('disabled')).toBeUndefined()
  })

  it('still connects a login gone back from once Meta\'s window finishes it', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    await wrapper.find('.meta-signup-back').trigger('click')
    // Meta's window was finished after all: the server says so
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'finishing' })
    await backInView()
    expect(progress(wrapper).text()).toContain('Connecting WhatsApp')
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'connected', account: NUMBER as any })
    await backInView()
    expect(wrapper.text()).toContain('Shop')
  })

  it('has no way back once the connection is being finished', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-back').exists()).toBe(true)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'finishing' })
    await backInView()
    expect(wrapper.find('.meta-signup-back').exists()).toBe(false)
    expect(progress(wrapper).text()).toContain('This takes a few seconds.')
  })

  it('says it is finishing the connection, then shows the connected number', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'finishing' })
    await backInView()
    expect(progress(wrapper).text()).toContain('Connecting WhatsApp')
    expect(button(wrapper).attributes('disabled')).toBeDefined()

    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'connected', account: NUMBER as any })
    await backInView()
    expect(wrapper.text()).toContain('Shop is connected')
    expect(toast.success).toHaveBeenCalledWith('Connected Shop')
    expect(channelsService.forgetMetaSignup).toHaveBeenCalledWith(state())
    // Redeemed on the server only
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it('shows what to tap in Meta\'s window, and marks ChatterMate\'s own step once it finishes', async () => {
    const wrapper = await open()
    const steps = wrapper.findAll('.signup-steps li')
    expect(steps).toHaveLength(4)
    expect(wrapper.find('[aria-current="step"]').exists()).toBe(false)
    await signUp(wrapper)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'finishing' })
    await backInView()
    expect(wrapper.find('[aria-current="step"]').text()).toContain('ChatterMate finishes the connection by itself.')
  })

  it('passes on a code that reaches the page instead of redeeming it', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    answerLogin(state(), { code: 'CODE', reaches: 'message' })
    await flushPromises()
    expect(channelsService.deliverMetaSignup).toHaveBeenCalledWith(state(), { code: 'CODE', error: null })
    expect(progress(wrapper).text()).toContain('Connecting WhatsApp')
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it('shows why when the server couldn\'t connect it', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'failed', error: 'That number is already connected' })
    await backInView()
    expect(wrapper.find('.meta-signup-error').text()).toBe('That number is already connected')
    expect(button(wrapper).attributes('disabled')).toBeUndefined()
  })

  it('tells the server the number Meta\'s window named', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    window.dispatchEvent(new MessageEvent('message', {
      origin: 'https://www.facebook.com',
      data: JSON.stringify({ type: 'WA_EMBEDDED_SIGNUP', event: 'FINISH', data: { waba_id: '11', phone_number_id: '22' } }),
    }))
    await flushPromises()
    expect(channelsService.tellMetaSignup).toHaveBeenCalledWith(state(), { waba_id: '11', phone_number_id: '22', ordinary: true })
  })

  it('shows the extension\'s own steps once its way is chosen', async () => {
    const wrapper = await open()
    expect(wrapper.find('.signup-steps').text()).toContain('Pick or add your WhatsApp number')
    await wrapper.find('.choose').trigger('click')
    const steps = wrapper.findAll('.signup-steps li').map((step) => step.text())
    expect(steps[0]).toContain('Link the special app.')
    expect(steps).toHaveLength(4)
    expect(steps.at(-1)).toContain('ChatterMate finishes the connection by itself.')
  })

  it('registers the extension\'s way with what was chosen for it', async () => {
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(channelsService.startMetaSignup).toHaveBeenCalledWith(state(), expect.objectContaining({
      variant: 'phone_app', params: { imports: { chats: true, contacts: false } },
    }))
  })

  it('offers the Pages to pick from when a Messenger login has several', async () => {
    const wrapper = await open('messenger')
    await signUp(wrapper)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({
      status: 'pick_page', pages: [{ id: 'P1', name: 'Tea' }, { id: 'P2', name: 'Coffee' }], signup_token: 'SEALED',
    })
    await backInView()
    expect(wrapper.text()).toContain('Coffee')
    vi.mocked(channelsService.connectMessengerSignup).mockResolvedValue(PAGE_ACCOUNT as any)
    await wrapper.findAll('button').find((b) => b.text().includes('Coffee'))!.trigger('click')
    await flushPromises()
    expect(channelsService.connectMessengerSignup).toHaveBeenCalledWith({ signup_token: 'SEALED', page_id: 'P2' })
  })

  it('a dialog opened again sees the login through', async () => {
    const first = await open()
    await signUp(first)
    first.unmount()
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'connected', account: NUMBER as any })
    const wrapper = await open()
    await flushPromises()
    expect(wrapper.text()).toContain('Shop is connected')
    expect(pendingSignup()).toBeNull()
  })

  it('a reconnect opened again goes back to its signup to see it through', async () => {
    // A reconnect of that number, under way on the server
    const { startPendingSignup, markPendingOnServer } = await import('@/utils/metaSignupHandoff')
    const pending = startPendingSignup({ channel: 'whatsapp', redirectUri: CALLBACK, accountId: 'acc1', variant: null })
    markPendingOnServer(pending.state)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'finishing' })
    const wrapper = await open('whatsapp', NUMBER)
    await flushPromises()
    expect(progress(wrapper).text()).toContain('Connecting WhatsApp')
  })

  it('asks the server only while the login is under way', async () => {
    vi.useFakeTimers()
    const wrapper = await open()
    await signUp(wrapper)
    vi.mocked(channelsService.metaSignupStatus).mockResolvedValue({ status: 'connected', account: NUMBER as any })
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    vi.mocked(channelsService.metaSignupStatus).mockClear()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(channelsService.metaSignupStatus).not.toHaveBeenCalled()
  })

  it('connects in the page itself when the server can\'t take the login on', async () => {
    vi.mocked(channelsService.startMetaSignup).mockRejectedValue(new Error('offline'))
    vi.mocked(channelsService.connectWhatsAppEmbeddedSignup).mockResolvedValue(NUMBER as any)
    const wrapper = await open()
    await signUp(wrapper)
    answerLogin(state(), { code: 'CODE', reaches: 'message' })
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
    expect(wrapper.text()).toContain('Shop is connected')
  })
})
