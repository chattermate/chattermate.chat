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

// A Meta login finished through the server, for a page that hears nothing in
// the browser: framed inside another site (so the callback page writes into
// another localStorage), or the login opened in another browser. Here the
// callback page's own write and message never reach the page unless a test
// says so; only the server has the result.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { SERVER_POLL_MS, useSignupHandoff, type SignupServer } from '@/composables/useSignupHandoff'
import { SIGNUP_HANDOFF_TTL_MS, clearPendingSignup, pendingSignup } from '@/utils/metaSignupHandoff'
import { answerLogin, fakeMetaLogin } from '../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

/** The server's side: what it has for each state, handed out once. */
const fakeServer = () => {
  const kept = new Map<string, { code: string | null; error: string | null }>()
  const server = {
    register: vi.fn<SignupServer['register']>(async () => undefined),
    take: vi.fn(async (state: string) => {
      const found = kept.get(state) ?? null
      kept.delete(state)
      return found
    }),
  } satisfies SignupServer
  return { server, keep: (state: string, code: string | null, error: string | null = null) => kept.set(state, { code, error }) }
}

const page = (server?: SignupServer) => {
  const finish = vi.fn(async () => undefined)
  let handoff: ReturnType<typeof useSignupHandoff> | null = null
  const wrapper = mount(defineComponent({
    setup: () => {
      handoff = useSignupHandoff('whatsapp', finish, { server })
      return () => h('div')
    },
  }))
  return { finish, wrapper, start: () => handoff!.start((state) => `https://facebook.test/dialog?state=${state}`, { accountId: null, variant: null }), waiting: () => handoff!.waiting.value }
}

const backInView = async () => {
  document.dispatchEvent(new Event('visibilitychange'))
  await flushPromises()
}

const stateOf = (meta: ReturnType<typeof fakeMetaLogin>) => meta.urls[0].searchParams.get('state')!

describe('finishing a Meta login through the server', () => {
  beforeEach(() => clearPendingSignup())
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('registers the login with the server as the popup opens', () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    expect(page(server).start()).toBe(true)
    expect(server.register).toHaveBeenCalledWith(stateOf(meta))
  })

  it('still finishes from the popup message when that reaches the page, without asking the server', async () => {
    const meta = fakeMetaLogin({ code: 'BROWSER', reaches: 'message' })
    const { server } = fakeServer()
    const { finish, start } = page(server)
    start()
    await flushPromises()
    expect(finish).toHaveBeenCalledTimes(1)
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), expect.objectContaining({ code: 'BROWSER' }))
    expect(server.take).not.toHaveBeenCalled()
  })

  it('finishes from the server when the page comes back into view (popup cut off, storage not shared)', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start, waiting } = page(server)
    start()
    await backInView()
    expect(finish).not.toHaveBeenCalled()
    expect(waiting()).toBe(true)

    keep(stateOf(meta), 'SERVER')
    await backInView()
    expect(finish).toHaveBeenCalledTimes(1)
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), { state: stateOf(meta), code: 'SERVER', error: null })
    expect(waiting()).toBe(false)
    // Spent: nothing is left to finish again
    expect(pendingSignup()).toBeNull()
  })

  it('asks the server now and then while the popup is open', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    start()
    keep(stateOf(meta), 'SERVER')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(finish).toHaveBeenCalledTimes(1)
    // And stops once it has
    server.take.mockClear()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.take).not.toHaveBeenCalled()
  })

  it('keeps asking the server after a cut-off popup reads as closed', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    start()
    // Facebook's page cut the popup off: it reads as closed while still open
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 2)
    keep(stateOf(meta), 'SERVER')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(finish).toHaveBeenCalledTimes(1)
  })

  it('stops asking once the login\'s code has run out', async () => {
    vi.useFakeTimers()
    fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    page(server).start()
    await vi.advanceTimersByTimeAsync(SIGNUP_HANDOFF_TTL_MS + SERVER_POLL_MS)
    server.take.mockClear()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.take).not.toHaveBeenCalled()
  })

  it('asks only while the page is in view', async () => {
    vi.useFakeTimers()
    fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    page(server).start()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.take).not.toHaveBeenCalled()
    visibility.mockReturnValue('visible')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(server.take).toHaveBeenCalled()
  })

  it('a reloaded page keeps asking the server for the login it started', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const first = page(server)
    first.start()
    first.wrapper.unmount()
    const { finish } = page(server)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(finish).not.toHaveBeenCalled()
    keep(stateOf(meta), 'SERVER')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(finish).toHaveBeenCalledTimes(1)
  })

  it('finishes a login started before the page reloaded', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const first = page(server)
    first.start()
    first.wrapper.unmount()

    keep(stateOf(meta), 'SERVER')
    const { finish } = page(server)
    await flushPromises()
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), expect.objectContaining({ code: 'SERVER' }))
  })

  it('finishes with storage blocked', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    start()
    keep(stateOf(meta), 'SERVER')
    await backInView()
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), expect.objectContaining({ code: 'SERVER' }))
  })

  it('finishes once when the server and the popup both answer', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    start()
    const state = stateOf(meta)
    keep(state, 'SAME')
    // The server is asked, and the popup's message lands while it answers
    let answer: () => void = () => undefined
    server.take.mockImplementationOnce((asked) => new Promise((resolve) => {
      answer = () => resolve({ code: asked === state ? 'SAME' : null, error: null })
    }))
    document.dispatchEvent(new Event('visibilitychange'))
    answerLogin(state, { code: 'SAME', reaches: 'message' })
    await flushPromises()
    answer()
    await flushPromises()
    expect(finish).toHaveBeenCalledTimes(1)
  })

  it('passes on an error Meta sent back', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    start()
    keep(stateOf(meta), null, 'Permissions error')
    await backInView()
    expect(finish).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ code: null, error: 'Permissions error' }))
  })

  it('keeps waiting when the server can’t be reached, and finishes once it can', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, keep } = fakeServer()
    server.register.mockRejectedValueOnce(new Error('offline'))
    server.take.mockRejectedValueOnce(new Error('offline'))
    const { finish, start } = page(server)
    start()
    await backInView()
    expect(finish).not.toHaveBeenCalled()
    keep(stateOf(meta), 'SERVER')
    await backInView()
    expect(finish).toHaveBeenCalledTimes(1)
  })

  it('a login that opened elsewhere (no window here) still finishes through the server', async () => {
    const meta = fakeMetaLogin({ hold: true })
    meta.open.mockImplementation((url?: string | URL) => {
      meta.urls.push(new URL(String(url)))
      return null
    })
    const { server, keep } = fakeServer()
    const { finish, start } = page(server)
    expect(start()).toBe(false)
    expect(server.register).toHaveBeenCalledWith(stateOf(meta))
    keep(stateOf(meta), 'SERVER')
    await backInView()
    expect(finish).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ code: 'SERVER' }))
  })

  it('a window that never opened is not asked about until the page comes back into view', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    meta.open.mockReturnValue(null)
    const { server } = fakeServer()
    const { start } = page(server)
    expect(start()).toBe(false)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 5)
    expect(server.take).not.toHaveBeenCalled()
  })

  it('a page without the server never asks it (the dashboard)', async () => {
    fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { finish, start } = page()
    start()
    await backInView()
    expect(finish).not.toHaveBeenCalled()
    expect(server.take).not.toHaveBeenCalled()
  })
})
