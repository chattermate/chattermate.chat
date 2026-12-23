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

// The integrations page reopens a Meta dialog for a login that came back while
// it was closed, once it knows its accounts, and never over an open one.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { useResumedSignupDialog, type SignupsOnServer } from '@/composables/useResumedSignupDialog'
import { SERVER_POLL_MS } from '@/composables/useSignupHandoff'
import { clearPendingSignup, markPendingOnServer, pendingSignup, startPendingSignup, type PendingSignup } from '@/utils/metaSignupHandoff'
import { answerLogin } from '../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

const page = (dialogOpen = false, server?: SignupsOnServer, openWhileWaiting?: (pending: PendingSignup) => boolean) => {
  const open = vi.fn()
  let resumed: ReturnType<typeof useResumedSignupDialog> | null = null
  mount(defineComponent({
    setup: () => {
      resumed = useResumedSignupDialog(open, () => dialogOpen, server, openWhileWaiting)
      return () => h('div')
    },
  }))
  return { open, accountsLoaded: () => resumed!.accountsLoaded() }
}

const started = (accountId: string | null = 'acc1') =>
  startPendingSignup({ channel: 'messenger', redirectUri: 'https://app.test/cb', accountId, variant: null })

describe('reopening a Meta dialog for a login that came back', () => {
  beforeEach(() => clearPendingSignup())

  it('once the page knows its accounts', () => {
    const pending = started()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    const { open, accountsLoaded } = page()
    expect(open).not.toHaveBeenCalled()
    accountsLoaded()
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ channel: 'messenger', accountId: 'acc1' }))
  })

  it('when the result lands later', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    expect(open).not.toHaveBeenCalled()
    answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('never over a dialog already open, which finishes it itself', () => {
    const pending = started()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    const { open, accountsLoaded } = page(true)
    accountsLoaded()
    expect(open).not.toHaveBeenCalled()
  })

  it('not in a tab in the background, which would race the one in front for the code', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    try {
      answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
      expect(open).not.toHaveBeenCalled()
    } finally {
      visibility.mockRestore()
    }
  })

  it("on the window's message, when the dialog was closed while it was open", () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    // This tab wrote nothing, so only the message comes
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state: pending.state } }))
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('not for a message from another site', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    window.dispatchEvent(new MessageEvent('message', { origin: 'https://evil.test', data: { source: 'meta-oauth' } }))
    expect(open).not.toHaveBeenCalled()
  })

  it('not for a login with nothing back yet', () => {
    started()
    const { open, accountsLoaded } = page()
    accountsLoaded()
    document.dispatchEvent(new Event('visibilitychange'))
    expect(open).not.toHaveBeenCalled()
  })
})


describe('reopening a Meta dialog for a login the server finishes', () => {
  const server = () => ({
    status: vi.fn<SignupsOnServer['status']>(async () => ({ status: 'waiting' })),
    latest: vi.fn<SignupsOnServer['latest']>(async () => null),
  })

  const onServer = () => {
    const pending = started()
    markPendingOnServer(pending.state)
    return pending
  }

  beforeEach(() => clearPendingSignup())
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('once the server has its code or its end', async () => {
    const pending = onServer()
    const found = server()
    const { open, accountsLoaded } = page(false, found)
    accountsLoaded()
    await flushPromises()
    expect(found.status).toHaveBeenCalledWith(pending.state)
    expect(open).not.toHaveBeenCalled()

    found.status.mockResolvedValue({ status: 'finishing' })
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ state: pending.state, accountId: 'acc1' }))
  })

  it('on a phone, once for a login still waiting, then again at its end', async () => {
    vi.useFakeTimers()
    const pending = onServer()
    const found = server()
    const { open, accountsLoaded } = page(false, found, () => true)
    accountsLoaded()
    await vi.advanceTimersByTimeAsync(0)
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ state: pending.state }))
    // Closed again while it still waits: left closed
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(open).toHaveBeenCalledTimes(1)
    found.status.mockResolvedValue({ status: 'connected' })
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(open).toHaveBeenCalledTimes(2)
  })

  it('on a phone, not for a login still waiting that isn\'t its kind', async () => {
    onServer()
    const { open, accountsLoaded } = page(false, server(), (pending) => pending.channel === 'whatsapp')
    accountsLoaded()
    await flushPromises()
    expect(open).not.toHaveBeenCalled()
  })

  it('looks now and then while its dialog is closed', async () => {
    vi.useFakeTimers()
    onServer()
    const found = server()
    const { open, accountsLoaded } = page(false, found)
    accountsLoaded()
    await vi.advanceTimersByTimeAsync(0)
    found.status.mockResolvedValue({ status: 'connected' })
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS)
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('a page that can\'t keep anything finds the person\'s last login with the server', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    const found = server()
    const pending: PendingSignup = {
      state: 's1', channel: 'whatsapp', redirectUri: 'https://app.test/cb', returnTo: '/', accountId: null,
      variant: null, onServer: true, startedAt: Date.now(),
    }
    found.latest.mockResolvedValue({ pending, status: 'connected' })
    const { open, accountsLoaded } = page(false, found)
    accountsLoaded()
    await flushPromises()
    expect(open).toHaveBeenCalledWith(pending)
    // Kept, so the dialog sees it through
    expect(pendingSignup()?.state).toBe('s1')
  })

  it('a page that keeps its logins never takes up one another tab started', async () => {
    const found = server()
    found.latest.mockResolvedValue({
      pending: { state: 's1', channel: 'whatsapp', redirectUri: '', returnTo: '/', accountId: null, variant: null, startedAt: Date.now() },
      status: 'connected',
    })
    const { open, accountsLoaded } = page(false, found)
    accountsLoaded()
    await flushPromises()
    expect(found.latest).not.toHaveBeenCalled()
    expect(open).not.toHaveBeenCalled()
  })

  it('leaves a login still in Meta\'s window alone', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    const found = server()
    found.latest.mockResolvedValue({
      pending: { state: 's1', channel: 'whatsapp', redirectUri: '', returnTo: '/', accountId: null, variant: null, startedAt: Date.now() },
      status: 'waiting',
    })
    const { open, accountsLoaded } = page(false, found)
    accountsLoaded()
    await flushPromises()
    expect(open).not.toHaveBeenCalled()
    expect(pendingSignup()).toBeNull()
  })

  it('stops asking about a login the server doesn\'t keep', async () => {
    vi.useFakeTimers()
    started()
    const found = server()
    found.status.mockResolvedValue(null)
    const { accountsLoaded } = page(false, found)
    accountsLoaded()
    await vi.advanceTimersByTimeAsync(SERVER_POLL_MS * 3)
    expect(found.status).toHaveBeenCalledTimes(1)
  })

  it('never over a dialog already open, nor when the server can\'t be reached', async () => {
    onServer()
    const found = server()
    found.status.mockResolvedValue({ status: 'connected' })
    const openDialog = page(true, found)
    openDialog.accountsLoaded()
    await flushPromises()
    expect(openDialog.open).not.toHaveBeenCalled()

    found.status.mockRejectedValue(new Error('offline'))
    const offline = page(false, found)
    offline.accountsLoaded()
    await flushPromises()
    expect(offline.open).not.toHaveBeenCalled()
  })
})
