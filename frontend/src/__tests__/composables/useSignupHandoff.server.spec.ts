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
// A Meta login the server finishes: the page registers it as the popup opens,
// passes on whatever comes back to it, and asks how it is going until the
// server says how it ended. The callback page's own write and message never
// reach the page here unless a test says so; the server has the code.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { SERVER_POLL_MS, useSignupHandoff, type ServerSignupStatus, type SignupServer } from '@/composables/useSignupHandoff'
import {
  SIGNUP_HANDOFF_TTL_MS, clearPendingSignup, pendingSignup, signupResultFor, type PendingSignup,
} from '@/utils/metaSignupHandoff'
import { answerLogin, fakeMetaLogin } from '../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

type Outcome = ServerSignupStatus & { error?: string }

/** The server's side, as the backend keeps it: logins, the code Meta's window
 *  delivered (the first one wins), and how each ended once it is finished. */
const fakeServer = () => {
  const logins = new Map<string, PendingSignup>()
  const codes = new Map<string, { code: string | null; error: string | null }>()
  const outcomes = new Map<string, Outcome>()
  const server = {
    register: vi.fn(async (pending: PendingSignup) => { logins.set(pending.state, pending) }),
    status: vi.fn(async (state: string): Promise<Outcome | null> => {
      if (!logins.has(state)) return null
      return outcomes.get(state) ?? { status: codes.has(state) ? 'finishing' : 'waiting' }
    }),
    deliver: vi.fn(async (state: string, result: { code: string | null; error: string | null }) => {
      if (!codes.has(state)) codes.set(state, result)
    }),
    tell: vi.fn(async () => undefined),
    forget: vi.fn(async () => undefined),
    latest: vi.fn(async (): Promise<PendingSignup | null> => null),
  } satisfies SignupServer<Outcome>
  return {
    server,
    codes,
    /** Meta's window delivered its code to the server itself */
    delivered: (state: string, code = 'SERVER') => codes.set(state, { code, error: null }),
    /** The server finished it */
    ended: (state: string, outcome: Outcome = { status: 'connected' }) => outcomes.set(state, outcome),
    forgetAll: () => logins.clear(),
  }
}

const page = (server?: SignupServer<Outcome>, channel: 'whatsapp' | 'messenger' = 'whatsapp', onePageAtATime = false) => {
  const finish = vi.fn(async () => undefined)
  const settled = vi.fn()
  const nothingBack = vi.fn()
  let handoff: ReturnType<typeof useSignupHandoff<Outcome>> | null = null
  const wrapper = mount(defineComponent({
    setup: () => {
      handoff = useSignupHandoff<Outcome>(channel, finish, { server, settled, nothingBack, onePageAtATime })
      return () => h('div')
    },
  }))
  return {
    finish,
    settled,
    nothingBack,
    wrapper,
    start: (details: { variant?: Record<string, unknown> } = {}) =>
      handoff!.start((state) => `https://facebook.test/dialog?state=${state}`, { accountId: null, variant: details.variant ?? null }),
    tell: (session: { waba_id: string }) => handoff!.tell(session),
    waiting: () => handoff!.waiting.value,
    finishing: () => handoff!.finishing.value,
  }
}

const backInView = async () => {
  document.dispatchEvent(new Event('visibilitychange'))
  await flushPromises()
}

const stateOf = (meta: ReturnType<typeof fakeMetaLogin>) => meta.urls[0].searchParams.get('state')!

describe('a Meta login the server finishes', () => {
  beforeEach(() => clearPendingSignup())
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('is registered with the server as the popup opens', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    expect(page(server).start()).toBe(true)
    expect(server.register).toHaveBeenCalledWith(expect.objectContaining({
      state: stateOf(meta), redirectUri: `${window.location.origin}/meta-oauth-callback.html`,
    }))
    await flushPromises()
    expect(pendingSignup()?.onServer).toBe(true)
  })

  it('passes on a code that reaches the page, never redeeming it here, and shows it finishing', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, codes } = fakeServer()
    const { finish, settled, start, waiting, finishing } = page(server)
    start()
    await flushPromises()
    answerLogin(stateOf(meta), { code: 'BROWSER', reaches: 'message' })
    await flushPromises()
    expect(codes.get(stateOf(meta))).toEqual({ code: 'BROWSER', error: null })
    expect(finish).not.toHaveBeenCalled()
    expect(settled).not.toHaveBeenCalled()
    expect(waiting()).toBe(false)
    expect(finishing()).toBe(true)
  })

  it('passes on a result written down where the page can read it, once', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { start } = page(server)
    start()
    await flushPromises()
    answerLogin(stateOf(meta), { code: 'WRITTEN', reaches: 'storage' })
    await flushPromises()
    await backInView()
    expect(server.deliver).toHaveBeenCalledTimes(1)
    expect(server.deliver).toHaveBeenCalledWith(stateOf(meta), expect.objectContaining({ code: 'WRITTEN' }))
  })

  it('keeps a result written down until the server has it, and hands it over again', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, codes } = fakeServer()
    const delivering = server.deliver.getMockImplementation()!
    server.deliver.mockRejectedValue(new Error('offline'))
    const { start, finishing } = page(server)
    start()
    await flushPromises()
    answerLogin(stateOf(meta), { code: 'WRITTEN', reaches: 'storage' })
    await flushPromises()
    expect(codes.has(stateOf(meta))).toBe(false)
    expect(signupResultFor(stateOf(meta))?.code).toBe('WRITTEN')
    expect(finishing()).toBe(true)

    server.deliver.mockImplementation(delivering)
    await backInView()
    expect(codes.get(stateOf(meta))).toEqual({ code: 'WRITTEN', error: null })
    expect(signupResultFor(stateOf(meta))).toBeNull()
  })

  it('hands a message\'s code over again while the server still waits for it', async () => {
    vi.useFakeTimers()
    try {
      const meta = fakeMetaLogin({ hold: true })
      const { server, codes } = fakeServer()
      const delivering = server.deliver.getMockImplementation()!
      server.deliver.mockRejectedValue(new Error('offline'))
      page(server).start()
      await vi.advanceTimersByTimeAsync(0)
      answerLogin(stateOf(meta), { code: 'SENT', reaches: 'message' })
      await vi.advanceTimersByTimeAsync(0)
      expect(codes.has(stateOf(meta))).toBe(false)
      server.deliver.mockImplementation(delivering)
      await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
      expect(codes.get(stateOf(meta))).toEqual({ code: 'SENT', error: null })
    } finally {
      vi.useRealTimers()
    }
  })

  it('settles once the server says how it ended, then forgets it', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, delivered, ended } = fakeServer()
    const { settled, start, waiting, finishing } = page(server)
    start()
    delivered(stateOf(meta))
    await backInView()
    expect(finishing()).toBe(true)
    expect(waiting()).toBe(false)
    ended(stateOf(meta), { status: 'connected' })
    await backInView()
    await backInView()
    expect(settled).toHaveBeenCalledTimes(1)
    expect(settled).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), { status: 'connected' })
    expect(server.forget).toHaveBeenCalledWith(stateOf(meta))
    expect(finishing()).toBe(false)
    expect(pendingSignup()).toBeNull()
  })

  it('settles with the reason when the server couldn\'t connect it', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    start()
    ended(stateOf(meta), { status: 'failed', error: 'That number is already connected' })
    await backInView()
    expect(settled).toHaveBeenCalledWith(expect.anything(), { status: 'failed', error: 'That number is already connected' })
  })

  it('asks now and then while the popup is open, and stops once it has ended', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    start()
    ended(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).toHaveBeenCalledTimes(1)
    server.status.mockClear()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.status).not.toHaveBeenCalled()
  })

  it('hears the server as soon as a phone unfreezes the page, without a reload', async () => {
    vi.useFakeTimers()
    try {
      const meta = fakeMetaLogin({ hold: true })
      const { server, ended } = fakeServer()
      const { settled, start } = page(server)
      start()
      await vi.advanceTimersByTimeAsync(0)
      // Frozen in the background: its timers don't run, so it asks only once it's back
      const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
      ended(stateOf(meta))
      server.status.mockClear()
      visibility.mockReturnValue('visible')
      document.dispatchEvent(new Event('resume'))
      await vi.advanceTimersByTimeAsync(0)
      expect(server.status).toHaveBeenCalled()
      expect(settled).toHaveBeenCalledTimes(1)
    } finally {
      vi.restoreAllMocks()
      vi.useRealTimers()
    }
  })

  it('keeps asking after a cut-off popup reads as closed', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    start()
    // Facebook's page cut the popup off: it reads as closed while still open
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 2)
    ended(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('says nothing came back once the popup is gone and the page in front, and still settles a late end', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, nothingBack, start, waiting } = page(server)
    start()
    // Back on Meta's last page closed it before it sent anything
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(600)
    expect(waiting()).toBe(false)
    expect(nothingBack).toHaveBeenCalledTimes(1)
    ended(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('says nothing of the kind when the server has the code by the time the popup is gone', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    const meta = fakeMetaLogin({ hold: true })
    const { server, delivered } = fakeServer()
    const { nothingBack, start, finishing } = page(server)
    start()
    // The callback page delivered it, then closed
    delivered(stateOf(meta))
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(600)
    expect(finishing()).toBe(true)
    expect(nothingBack).not.toHaveBeenCalled()
  })

  it('says nothing of the kind when the server can\'t be asked whether it heard', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { nothingBack, start, waiting } = page(server)
    start()
    await vi.advanceTimersByTimeAsync(0)
    server.status.mockRejectedValue(new Error('offline'))
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(600)
    expect(waiting()).toBe(false)
    expect(nothingBack).not.toHaveBeenCalled()
  })

  it('says nothing of the kind while a popup that reads as closed is still in front', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(false)
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { nothingBack, start, waiting } = page(server)
    start()
    meta.popup.closed = true
    await vi.advanceTimersByTimeAsync(600)
    expect(waiting()).toBe(true)
    expect(nothingBack).not.toHaveBeenCalled()
  })

  it('stops asking, and showing it finishing, once the login\'s code has run out', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, delivered } = fakeServer()
    const { start, finishing, waiting } = page(server)
    start()
    // Its finish was lost on the server: it never says how it ended
    delivered(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(finishing()).toBe(true)
    await vi.advanceTimersByTimeAsync(SIGNUP_HANDOFF_TTL_MS)
    expect(finishing()).toBe(false)
    expect(waiting()).toBe(false)
    server.status.mockClear()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.status).not.toHaveBeenCalled()
  })

  it('ends a login the server no longer keeps', async () => {
    fakeMetaLogin({ hold: true })
    const { server, forgetAll } = fakeServer()
    const { settled, start, waiting } = page(server)
    start()
    await flushPromises()
    forgetAll()
    await backInView()
    expect(settled).not.toHaveBeenCalled()
    expect(waiting()).toBe(false)
    expect(pendingSignup()).toBeNull()
  })

  it('asks only while the page is in view', async () => {
    vi.useFakeTimers()
    fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    page(server).start()
    await vi.advanceTimersByTimeAsync(0)
    server.status.mockClear()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(server.status).not.toHaveBeenCalled()
    visibility.mockReturnValue('visible')
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(server.status).toHaveBeenCalled()
  })

  it('a reloaded page follows the login it started to the end', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const first = page(server)
    first.start()
    await vi.advanceTimersByTimeAsync(0)
    first.wrapper.unmount()
    const { settled, nothingBack } = page(server)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).not.toHaveBeenCalled()
    // Beside the popup on a computer: it may still be open
    expect(nothingBack).not.toHaveBeenCalled()
    ended(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).toHaveBeenCalledTimes(1)
  })

  /** On a phone: the page reloaded while Meta's window was in front. */
  const reloadedOnAPhone = async () => {
    const meta = fakeMetaLogin({ hold: true })
    const fake = fakeServer()
    const first = page(fake.server, 'whatsapp', true)
    first.start()
    await vi.advanceTimersByTimeAsync(0)
    first.wrapper.unmount()
    return { meta, fake }
  }

  it('a page a phone reloaded says nothing came back once in front, and still settles a late end', async () => {
    vi.useFakeTimers()
    const { meta, fake } = await reloadedOnAPhone()
    const { settled, nothingBack } = page(fake.server, 'whatsapp', true)
    await vi.advanceTimersByTimeAsync(0)
    expect(nothingBack).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(nothingBack).toHaveBeenCalledTimes(1)
    fake.ended(stateOf(meta))
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('a page a phone reloaded says so only once it is in front', async () => {
    vi.useFakeTimers()
    const { fake } = await reloadedOnAPhone()
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const { nothingBack } = page(fake.server, 'whatsapp', true)
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(nothingBack).not.toHaveBeenCalled()
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    await backInView()
    expect(nothingBack).toHaveBeenCalledTimes(1)
  })

  it('a page a phone reloaded says nothing of the kind once the server has the code', async () => {
    vi.useFakeTimers()
    const { meta, fake } = await reloadedOnAPhone()
    fake.delivered(stateOf(meta))
    const { nothingBack, finishing } = page(fake.server, 'whatsapp', true)
    await vi.advanceTimersByTimeAsync(0)
    expect(finishing()).toBe(true)
    expect(nothingBack).not.toHaveBeenCalled()
  })

  it('a page a phone reloaded says nothing of the kind for a login it starts itself', async () => {
    vi.useFakeTimers()
    fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { nothingBack, start } = page(server, 'whatsapp', true)
    await vi.advanceTimersByTimeAsync(0)
    start()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 2)
    expect(nothingBack).not.toHaveBeenCalled()
  })

  it('a page opened again where storage is blocked finds the login with the server', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const first = page(server)
    first.start()
    await flushPromises()
    first.wrapper.unmount()
    // Gone with the page: a new one keeps nothing
    clearPendingSignup()
    const login = server.register.mock.calls[0][0]
    server.latest.mockResolvedValue({ ...login, onServer: true })
    ended(stateOf(meta))
    const { settled } = page(server)
    await flushPromises()
    expect(server.latest).toHaveBeenCalled()
    expect(settled).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), { status: 'connected' })
  })

  it('a page reloaded before the server answered follows it there, never redeeming the code beside it', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const registering = server.register.getMockImplementation()!
    // Taken on by the server, though the page that asked was gone before its answer
    server.register.mockImplementationOnce((pending) => {
      void registering(pending)
      return new Promise(() => undefined)
    })
    const first = page(server)
    await flushPromises()
    first.start()
    first.wrapper.unmount()
    expect(pendingSignup()?.onServer).toBeUndefined()
    answerLogin(stateOf(meta), { code: 'CODE', reaches: 'storage' })
    ended(stateOf(meta))
    const { settled, finish } = page(server)
    await flushPromises()
    expect(settled).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), { status: 'connected' })
    expect(finish).not.toHaveBeenCalled()
  })

  it('a reloaded page has the server take on a login it never heard of', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    server.register.mockImplementationOnce(() => new Promise(() => undefined))
    const first = page(server)
    await flushPromises()
    first.start()
    first.wrapper.unmount()
    const { finish } = page(server)
    await flushPromises()
    expect(server.register).toHaveBeenCalledTimes(2)
    expect(server.register.mock.calls[1][0].state).toBe(stateOf(meta))
    expect(pendingSignup()?.onServer).toBe(true)
    expect(finish).not.toHaveBeenCalled()
  })

  it('a reloaded page finishes a variant\'s login itself when the server never heard of it', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    server.register.mockImplementationOnce(() => new Promise(() => undefined))
    const first = page(server)
    await flushPromises()
    first.start({ variant: { imports: { chats: true } } })
    first.wrapper.unmount()
    answerLogin(stateOf(meta), { code: 'CODE', reaches: 'storage' })
    const { finish } = page(server)
    await flushPromises()
    expect(server.register).toHaveBeenCalledTimes(1)
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), expect.objectContaining({ code: 'CODE' }))
  })

  it('a page that keeps its logins never takes up one another tab started', async () => {
    const { server } = fakeServer()
    server.latest.mockResolvedValue({
      state: 'other', channel: 'whatsapp', redirectUri: '', returnTo: '/', accountId: null, variant: null,
      onServer: true, startedAt: Date.now(),
    })
    page(server, 'whatsapp')
    await flushPromises()
    expect(server.latest).not.toHaveBeenCalled()
    expect(server.status).not.toHaveBeenCalled()
  })

  it('leaves another channel\'s login to its own dialog', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    const { server } = fakeServer()
    server.latest.mockResolvedValue({
      state: 'other', channel: 'messenger', redirectUri: '', returnTo: '/', accountId: null, variant: null,
      onServer: true, startedAt: Date.now(),
    })
    page(server, 'whatsapp')
    await flushPromises()
    expect(server.status).not.toHaveBeenCalled()
  })

  it('tells the server the number Meta\'s window named', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { start, tell } = page(server)
    start()
    await tell({ waba_id: '1' })
    expect(server.tell).toHaveBeenCalledWith(stateOf(meta), { waba_id: '1' })
  })

  it('finishes the login itself when the server can\'t take it on', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    server.register.mockRejectedValueOnce(new Error('offline'))
    const { finish, start } = page(server)
    start()
    await flushPromises()
    answerLogin(stateOf(meta), { code: 'BROWSER', reaches: 'message' })
    await flushPromises()
    expect(finish).toHaveBeenCalledWith(expect.objectContaining({ state: stateOf(meta) }), expect.objectContaining({ code: 'BROWSER' }))
    expect(server.deliver).not.toHaveBeenCalled()
  })

  it('keeps asking when the server can\'t be reached for a while', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    start()
    await flushPromises()
    server.status.mockRejectedValueOnce(new Error('offline'))
    ended(stateOf(meta))
    await backInView()
    expect(settled).not.toHaveBeenCalled()
    await backInView()
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('settles once when the popup\'s message and a look at the server land together', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    start()
    await flushPromises()
    ended(stateOf(meta))
    document.dispatchEvent(new Event('visibilitychange'))
    answerLogin(stateOf(meta), { code: 'SAME', reaches: 'message' })
    await flushPromises()
    await backInView()
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('a login that opened elsewhere (no window here) is asked about when the page comes back', async () => {
    vi.useFakeTimers()
    const meta = fakeMetaLogin({ hold: true })
    meta.open.mockImplementation((url?: string | URL) => {
      meta.urls.push(new URL(String(url)))
      return null
    })
    const { server, ended } = fakeServer()
    const { settled, start } = page(server)
    expect(start()).toBe(false)
    expect(server.register).toHaveBeenCalled()
    // No window to wait for: not asked meanwhile
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 5)
    expect(server.status).not.toHaveBeenCalled()
    ended(stateOf(meta))
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(0)
    expect(settled).toHaveBeenCalledTimes(1)
  })

  it('a page without the server finishes the login itself', async () => {
    const meta = fakeMetaLogin({ hold: true })
    const { server } = fakeServer()
    const { finish, start } = page()
    start()
    answerLogin(stateOf(meta), { code: 'BROWSER', reaches: 'message' })
    await flushPromises()
    expect(finish).toHaveBeenCalledTimes(1)
    expect(server.status).not.toHaveBeenCalled()
  })
})
