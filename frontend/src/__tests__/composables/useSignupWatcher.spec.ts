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

// Anywhere in the dashboard: a one-click login the server finishes while the
// person is on another page, or the app was in the background, is told about
// without a reload.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { useSignupWatcher, type SignupWatchServer } from '@/composables/useSignupWatcher'
import { useResumedSignupDialog } from '@/composables/useResumedSignupDialog'
import { SERVER_POLL_MS } from '@/composables/useSignupHandoff'
import { clearPendingSignup, markPendingOnServer, pendingSignup, startPendingSignup } from '@/utils/metaSignupHandoff'
import { answerLogin } from '../stubs/metaLoginPopup'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }),
}))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: mocks.push }) }))
vi.mock('vue-sonner', () => ({ toast: mocks.toast }))

enableAutoUnmount(afterEach)

type Found = { status: string; error?: string } | null

const fakeServer = (found: Found = { status: 'waiting' }) => ({
  status: vi.fn(async (): Promise<Found> => found),
  forget: vi.fn(async () => undefined),
}) satisfies SignupWatchServer

const anotherPage = (server: SignupWatchServer) => mount(defineComponent({
  setup: () => {
    useSignupWatcher(server)
    return () => h('div')
  },
}))

/** The page whose dialogs follow their own logins, mounted beside the layout. */
const integrationsPage = () => mount(defineComponent({
  setup: () => {
    useResumedSignupDialog(vi.fn(), () => false)
    return () => h('div')
  },
}))

/** The phone puts the dashboard in the background (true) or brings it back. */
const inBackground = (hidden: boolean) => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') })
  document.dispatchEvent(new Event('visibilitychange'))
}

const startedOnServer = (channel: 'whatsapp' | 'messenger' = 'whatsapp') => {
  const pending = startPendingSignup({ channel, redirectUri: 'https://app.test/cb', accountId: null, variant: null })
  markPendingOnServer(pending.state)
  return pending
}

describe('a one-click login that ends while the person is elsewhere', () => {
  beforeEach(() => {
    clearPendingSignup()
    vi.clearAllMocks()
    inBackground(false)
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('says it connected, and is done with it', async () => {
    const pending = startedOnServer()
    const server = fakeServer({ status: 'connected' })
    anotherPage(server)
    await flushPromises()
    expect(mocks.toast.success).toHaveBeenCalledWith('WhatsApp connected')
    expect(pendingSignup()).toBeNull()
    expect(server.forget).toHaveBeenCalledWith(pending.state)
  })

  it('says why it failed', async () => {
    startedOnServer()
    anotherPage(fakeServer({ status: 'failed', error: 'That number is already connected' }))
    await flushPromises()
    expect(mocks.toast.error).toHaveBeenCalledWith("WhatsApp wasn't connected", { description: 'That number is already connected' })
    expect(pendingSignup()).toBeNull()
  })

  it('offers the way to its dialog when a Page is to be picked, once', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('messenger')
    const server = fakeServer({ status: 'pick_page' })
    anotherPage(server)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    const [message, options] = mocks.toast.mock.calls[0] as [string, { action: { onClick: () => void } }]
    expect(message).toBe('Choose your Page to finish connecting Messenger')
    options.action.onClick()
    expect(mocks.push).toHaveBeenCalledWith(pending.returnTo)
    // Kept: the dialog finishes it
    expect(pendingSignup()?.state).toBe(pending.state)
  })

  it('offers the way to its dialog when a WhatsApp number is to be chosen', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('whatsapp')
    anotherPage(fakeServer({ status: 'pick_number', pick_id: 'p', numbers: [] }))
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast.mock.calls[0][0]).toBe('Choose your number to finish connecting WhatsApp')
    expect(pendingSignup()?.state).toBe(pending.state)
  })

  it('offers it again once the app is back in front after it was put away, not on every look', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('messenger')
    anotherPage(fakeServer({ status: 'pick_page' }))
    await vi.advanceTimersByTimeAsync(0)
    const [, options] = mocks.toast.mock.calls[0] as [string, { id: string; closeButton: boolean; onDismiss: () => void }]
    expect(options).toMatchObject({ id: `meta-signup-${pending.state}`, closeButton: true })

    // Swiped or closed: it stays away while the person is here
    options.onDismiss()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(mocks.toast).toHaveBeenCalledTimes(1)

    // Back in front without having been in the background (a computer's
    // window focused again): still away
    window.dispatchEvent(new Event('focus'))
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast).toHaveBeenCalledTimes(1)

    // The phone was in another app and the dashboard is in front again: offered again, as the same one
    inBackground(true)
    inBackground(false)
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast).toHaveBeenCalledTimes(2)
    expect(mocks.toast.mock.calls[1][1]).toMatchObject({ id: `meta-signup-${pending.state}` })
  })

  it('keeps asking the server while it offers, and withdraws the offer once the login ended elsewhere', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('messenger')
    const server = fakeServer({ status: 'pick_page' })
    anotherPage(server)
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    // Still pick_page: asked again, not offered twice
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(server.status).toHaveBeenCalledTimes(2)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    // The Page was picked on another device
    server.status.mockResolvedValue({ status: 'connected' })
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(mocks.toast.dismiss).toHaveBeenCalledWith(`meta-signup-${pending.state}`)
    expect(mocks.toast.success).toHaveBeenCalledWith('Messenger connected')
  })

  it('withdraws the offer when a page that follows its logins opens', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('messenger')
    anotherPage(fakeServer({ status: 'pick_page' }))
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    integrationsPage()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(mocks.toast.dismiss).toHaveBeenCalledWith(`meta-signup-${pending.state}`)
  })

  it('withdraws the offer once the login ends some other way', async () => {
    vi.useFakeTimers()
    const pending = startedOnServer('messenger')
    anotherPage(fakeServer({ status: 'pick_page' }))
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    // Its dialog, in another tab, saw it through
    clearPendingSignup()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(mocks.toast.dismiss).toHaveBeenCalledWith(`meta-signup-${pending.state}`)
  })

  it('offers the way to its dialog for a login the server doesn\'t have, which this browser must finish', async () => {
    const pending = startPendingSignup({ channel: 'whatsapp', redirectUri: 'https://app.test/cb', accountId: null, variant: null })
    answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
    anotherPage(fakeServer(null))
    await flushPromises()
    expect(mocks.toast).toHaveBeenCalledWith('Finish connecting WhatsApp', expect.objectContaining({ action: expect.anything() }))
  })

  it('follows the server for a login the page left before hearing the server took it on', async () => {
    // Registered, but the page went elsewhere before the answer marked it
    const pending = startPendingSignup({ channel: 'whatsapp', redirectUri: 'https://app.test/cb', accountId: null, variant: null })
    answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
    anotherPage(fakeServer({ status: 'connected' }))
    await flushPromises()
    expect(mocks.toast).not.toHaveBeenCalled()
    expect(mocks.toast.success).toHaveBeenCalledWith('WhatsApp connected')
  })

  it('keeps asking while it finishes, and stops for one the server doesn\'t keep', async () => {
    vi.useFakeTimers()
    startedOnServer()
    const server = fakeServer({ status: 'finishing' })
    anotherPage(server)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 2)
    expect(server.status).toHaveBeenCalledTimes(3)
    expect(mocks.toast.success).not.toHaveBeenCalled()

    server.status.mockResolvedValue(null)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.status).toHaveBeenCalledTimes(4)
  })

  it('asks nothing with no login under way', async () => {
    const server = fakeServer()
    anotherPage(server)
    await flushPromises()
    expect(server.status).not.toHaveBeenCalled()
  })

  it('hears as soon as the app is back from the background, not on its next tick', async () => {
    vi.useFakeTimers()
    startedOnServer()
    const server = fakeServer({ status: 'waiting' })
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    anotherPage(server)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 2)
    // In the background (a phone froze it): nothing asked
    expect(server.status).not.toHaveBeenCalled()

    // The login ended meanwhile; the app is unfrozen and shown again
    server.status.mockResolvedValue({ status: 'connected' })
    visibility.mockReturnValue('visible')
    document.dispatchEvent(new Event('resume'))
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.toast.success).toHaveBeenCalledWith('WhatsApp connected')
  })

  it('leaves the login to the page that opens its dialog, while it is mounted', async () => {
    startedOnServer()
    const server = fakeServer({ status: 'connected' })
    const integrations = mount(defineComponent({
      setup: () => {
        useResumedSignupDialog(vi.fn(), () => false)
        // The layout inside the page, with the watcher, mounts first
        return () => h(defineComponent({
          setup: () => {
            useSignupWatcher(server)
            return () => h('div')
          },
        }))
      },
    }))
    await flushPromises()
    expect(server.status).not.toHaveBeenCalled()

    integrations.unmount()
    anotherPage(server)
    await flushPromises()
    expect(mocks.toast.success).toHaveBeenCalledWith('WhatsApp connected')
  })
})
