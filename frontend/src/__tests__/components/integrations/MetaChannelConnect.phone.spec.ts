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

// One-click connect on a phone, where the login's window often can't get back
// to the dashboard that opened it: the browser reloads the dashboard while
// Facebook or WhatsApp is in front, or Facebook's page cuts the popup off.
// Whatever reaches the page, the code must still be used, once.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import type { SignupVariant } from '@/utils/metaSdk'

/** What the dialog says when Meta's window closed with nothing sent back */
const NOTHING_BACK = 'Facebook didn\'t send the connection back. Run it again and tap "Continue to feature setup" at the end.'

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
import { loadMetaSdk } from '@/utils/metaSdk'
import { SIGNUP_RESULT_KEY, clearPendingSignup, startPendingSignup } from '@/utils/metaSignupHandoff'
import MetaChannelConnect from '../../../components/integrations/MetaChannelConnect.vue'
import { answerLogin, fakeMetaLogin } from '../../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

const CALLBACK = `${window.location.origin}/meta-oauth-callback.html`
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

/** A login started on this page before it was reloaded, now answered */
const answeredBeforeReload = (channel: 'whatsapp' | 'messenger', details: { accountId?: string; variant?: Record<string, unknown> } = {}) => {
  const pending = startPendingSignup({ channel, redirectUri: CALLBACK, accountId: details.accountId ?? null, variant: details.variant ?? null })
  answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
}

describe('One-click connect on a phone', () => {
  let login: ReturnType<typeof fakeMetaLogin>

  beforeEach(() => {
    vi.clearAllMocks()
    extension.onMount = 'nothing'
    login = fakeMetaLogin({ code: 'CODE' })
    onPhone()
    vi.mocked(channelsService.getEmbeddedSignupConfig).mockResolvedValue(
      { enabled: true, app_id: 'APP', config_id: 'CFG', graph_version: 'v21.0', dialog_base: 'https://fb.test' })
    vi.mocked(channelsService.connectWhatsAppEmbeddedSignup).mockResolvedValue(NUMBER as any)
    variantConnect.mockResolvedValue(NUMBER)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    delete (window as any).FB
  })

  it("runs WhatsApp's signup in our own window, not the SDK's", async () => {
    const sdkLogin = vi.fn()
    ;(window as any).FB = { login: sdkLogin }
    const wrapper = await open()
    await signUp(wrapper)
    expect(sdkLogin).not.toHaveBeenCalled()
    expect(loadMetaSdk).not.toHaveBeenCalled()
    const url = login.urls[0]
    expect(url.origin + url.pathname).toBe('https://fb.test/v21.0/dialog/oauth')
    expect(url.searchParams.get('config_id')).toBe('CFG')
    expect(url.searchParams.get('redirect_uri')).toBe(CALLBACK)
    // The server reads the number from the signup: the message naming it never came
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it('finishes from the storage event when the window was cut off from the page', async () => {
    login.answer({ code: 'CODE', reaches: 'storage' })
    const wrapper = await open()
    await signUp(wrapper)
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it('stops waiting when the window reads as closed, says nothing came back, and still finishes a late result', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    try {
      login.answer({ code: 'CODE', hold: true })
      const wrapper = await open()
      await signUp(wrapper)
      expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeDefined()
      login.popup.closed = true
      await vi.advanceTimersByTimeAsync(600)
      expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeUndefined()
      // Back on Meta's last page closes the tab before it sends anything
      expect(wrapper.find('.meta-signup-error').text()).toBe(NOTHING_BACK)

      answerLogin(login.urls[0].searchParams.get('state'), { code: 'CODE', reaches: 'nothing' })
      document.dispatchEvent(new Event('visibilitychange'))
      await flushPromises()
      expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledTimes(1)
      expect(wrapper.find('.meta-signup-error').exists()).toBe(false)
    } finally {
      vi.useRealTimers()
      vi.mocked(document.hasFocus).mockRestore()
    }
  })

  it("keeps waiting while a window cut off from the page is still in front, until the page is again", async () => {
    vi.useFakeTimers()
    const inFront = vi.spyOn(document, 'hasFocus').mockReturnValue(false)
    try {
      login.answer({ code: 'CODE', hold: true })
      const wrapper = await open()
      await signUp(wrapper)
      // Facebook's page cut the window off: it reads as closed but is still open
      login.popup.closed = true
      await vi.advanceTimersByTimeAsync(600)
      expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeDefined()
      expect(wrapper.find('.meta-signup-error').exists()).toBe(false)

      // The person closes it without finishing and is back on the page
      inFront.mockReturnValue(true)
      window.dispatchEvent(new Event('focus'))
      await flushPromises()
      expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeUndefined()
      expect(wrapper.find('.meta-signup-error').text()).toBe(NOTHING_BACK)
      expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
      inFront.mockRestore()
    }
  })

  it('uses the code once when both the message and the storage event arrive', async () => {
    const wrapper = await open()
    await signUp(wrapper)
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it("finishes from the window's message when the browser blocks storage", async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    try {
      const wrapper = await open()
      await signUp(wrapper)
      expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
      expect(wrapper.text()).toContain('Shop is connected')
    } finally {
      vi.mocked(Storage.prototype.setItem).mockRestore()
    }
  })

  it("leaves a written-down result to storage, not the message, so another tab's login is never spent here", async () => {
    login.answer({ code: 'CODE', hold: true })
    const wrapper = await open()
    await signUp(wrapper)
    // Another tab took the result already (and with it the pending login); its message still reaches this page
    const state = login.urls[0].searchParams.get('state')
    clearPendingSignup()
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state, code: 'CODE', error: null } }))
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it("finishes from the window's message when its written-down result landed where this page can't read it", async () => {
    login.answer({ code: 'CODE', hold: true })
    const wrapper = await open()
    await signUp(wrapper)
    // Storage works here, but the window's write went to storage this page doesn't share
    expect(localStorage.getItem(SIGNUP_RESULT_KEY)).toBeNull()
    const state = login.urls[0].searchParams.get('state')
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state, code: 'CODE', error: null } }))
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Shop is connected')
    // Taken: nothing is left for a reload to finish again
    answerLogin(state, { code: 'CODE', reaches: 'storage' })
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledTimes(1)
  })

  it("ignores a message for a login this page didn't start", async () => {
    login.answer({ code: 'CODE', hold: true })
    const wrapper = await open()
    await signUp(wrapper)
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state: 'forged', code: 'EVIL', error: null } }))
    await flushPromises()
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it("leaves a new connect's login alone in another number's dialog, for its own", async () => {
    answeredBeforeReload('whatsapp')
    const wrapper = await open('whatsapp', NUMBER)
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
    // Still the number's own page, not the signup pane
    expect(wrapper.text()).toContain('Shop is connected')
    wrapper.unmount()
    await open()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
  })

  it('finishes a login that came back while the page was reloading', async () => {
    answeredBeforeReload('whatsapp')
    const wrapper = await open()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it('reconnecting after a reload brings back that number, not another', async () => {
    answeredBeforeReload('whatsapp', { accountId: 'acc1' })
    await open('whatsapp', { ...NUMBER, needs_reconnect: true })
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith(
      { code: 'CODE', redirect_uri: CALLBACK, phone_number_id: 'PN1' })
  })

  it("waits for the extension's way to be restored, then finishes it", async () => {
    extension.onMount = 'choose'
    answeredBeforeReload('whatsapp', { variant: { chosen: true } })
    const wrapper = await open()
    expect(variantConnect).toHaveBeenCalledWith('CODE', null, CALLBACK)
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Shop is connected')
  })

  it("never finishes the extension's signup the ordinary way", async () => {
    extension.onMount = 'ordinary'
    answeredBeforeReload('whatsapp', { variant: { chosen: true } })
    const wrapper = await open()
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
    expect(variantConnect).not.toHaveBeenCalled()
    expect(wrapper.find('.meta-signup-error').text()).toContain('start again')
  })

  it("keeps the extension's choice with the login", async () => {
    const wrapper = await open()
    await wrapper.find('.choose').trigger('click')
    await signUp(wrapper)
    expect(JSON.parse(login.urls[0].searchParams.get('extras')!)).toEqual({ setup: {}, featureType: 'special' })
    expect(variantConnect).toHaveBeenCalledWith('CODE', null, CALLBACK)
  })

  it('finishes Messenger after a reload too', async () => {
    vi.mocked(channelsService.listMessengerSignupPages).mockResolvedValue({ signup_token: 'sealed', pages: [{ id: 'PG1', name: 'Shop page' }], unavailable_notice: null } as any)
    vi.mocked(channelsService.connectMessengerSignup).mockResolvedValue({ ...NUMBER, channel_type: 'messenger', display_name: 'Shop page' } as any)
    answeredBeforeReload('messenger')
    await open('messenger')
    expect(channelsService.listMessengerSignupPages).toHaveBeenCalledWith('CODE', CALLBACK)
    expect(channelsService.connectMessengerSignup).toHaveBeenCalledWith({ signup_token: 'sealed', page_id: 'PG1' })
  })

  it("shows Meta's reason when the login was refused", async () => {
    login.answer({ error: 'Permissions error' })
    const wrapper = await open()
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').text()).toBe('Permissions error')
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it('says so when the browser blocks the window', async () => {
    login.open.mockReturnValue(null)
    const wrapper = await open()
    await signUp(wrapper)
    expect(wrapper.find('.meta-signup-error').text()).toContain('Popup blocked')
    expect(wrapper.find('.meta-signup-btn').attributes('disabled')).toBeUndefined()
  })

  it('finishes after a reload when the login replaced this page instead of opening a window', async () => {
    // Some in-app browsers load window.open's address in the page itself and return no window
    login.open.mockReturnValue(null)
    const before = await open()
    await signUp(before)
    const state = login.open.mock.calls[0][0] && new URL(String(login.open.mock.calls[0][0])).searchParams.get('state')
    before.unmount()
    // Meta sent the login back to the callback page, which wrote it down
    answerLogin(state, { code: 'CODE', reaches: 'nothing' })
    const after = await open()
    expect(channelsService.connectWhatsAppEmbeddedSignup).toHaveBeenCalledWith({ code: 'CODE', redirect_uri: CALLBACK })
    expect(after.text()).toContain('Shop is connected')
  })

  it("leaves another page's login alone", async () => {
    answeredBeforeReload('messenger')
    await open('whatsapp')
    expect(channelsService.connectWhatsAppEmbeddedSignup).not.toHaveBeenCalled()
  })

  it('keeps the SDK off phones', async () => {
    onPhone(false)
    const sdkLogin = vi.fn()
    ;(window as any).FB = { login: sdkLogin }
    const wrapper = await open()
    await signUp(wrapper)
    expect(sdkLogin).toHaveBeenCalled()
    expect(login.open).not.toHaveBeenCalled()
  })
})
