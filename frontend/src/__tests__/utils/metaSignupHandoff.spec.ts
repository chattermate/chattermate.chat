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

// What a Meta login leaves for the dashboard: only our own state's result is
// taken, once, and only while its code can still be used.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import {
  SIGNUP_HANDOFF_TTL_MS,
  SIGNUP_RESULT_KEY,
  awaitsResultHere,
  clearPendingSignup,
  hasSignupResult,
  pendingSignup,
  resumedSignupVariant,
  startPendingSignup,
  takeSignupResult,
} from '@/utils/metaSignupHandoff'

const start = (channel: 'whatsapp' | 'messenger' = 'whatsapp', variant: Record<string, unknown> | null = null, accountId: string | null = null) =>
  startPendingSignup({ channel, redirectUri: 'https://app.test/meta-oauth-callback.html', accountId, variant })

const answer = (state: string, code: string | null = 'CODE', error: string | null = null) =>
  localStorage.setItem(SIGNUP_RESULT_KEY, JSON.stringify({ state, code, error }))

describe('Meta login handoff', () => {
  beforeEach(() => clearPendingSignup())
  afterEach(() => vi.useRealTimers())

  it('hands over our own result once', () => {
    const pending = start()
    expect(hasSignupResult('whatsapp')).toBe(false)
    answer(pending.state)
    expect(hasSignupResult('whatsapp')).toBe(true)
    expect(takeSignupResult('whatsapp')).toEqual({ pending, result: { state: pending.state, code: 'CODE', error: null } })
    expect(takeSignupResult('whatsapp')).toBeNull()
    expect(pendingSignup()).toBeNull()
  })

  it("never takes a result for another login's state", () => {
    start()
    answer('someone-elses-state')
    expect(hasSignupResult('whatsapp')).toBe(false)
    expect(takeSignupResult('whatsapp')).toBeNull()
  })

  it("leaves another channel's result alone", () => {
    const pending = start('messenger')
    answer(pending.state)
    expect(takeSignupResult('whatsapp')).toBeNull()
    expect(hasSignupResult('messenger')).toBe(true)
  })

  it('a new login forgets the last one and its result', () => {
    const first = start()
    answer(first.state)
    const second = start()
    expect(second.state).not.toBe(first.state)
    expect(hasSignupResult('whatsapp')).toBe(false)
  })

  it('is forgotten once its code can no longer be used', () => {
    vi.useFakeTimers()
    const pending = start()
    answer(pending.state)
    vi.advanceTimersByTime(SIGNUP_HANDOFF_TTL_MS)
    expect(pendingSignup()).toBeNull()
    expect(takeSignupResult('whatsapp')).toBeNull()
  })

  it('comes back to this page only', () => {
    window.history.replaceState({}, '', '/settings/integrations')
    expect(start().returnTo).toBe('/settings/integrations')
  })

  it('shrugs off unreadable storage', () => {
    localStorage.setItem('cm.metaSignup.pending', '{not json')
    answer('x')
    expect(pendingSignup()).toBeNull()
    expect(hasSignupResult()).toBe(false)
  })

  it("keeps an extension's choice for a WhatsApp login that came back", () => {
    const pending = start('whatsapp', { imports: { chats: true, contacts: false } })
    expect(resumedSignupVariant()).toBeNull()
    answer(pending.state)
    expect(resumedSignupVariant()).toEqual({ imports: { chats: true, contacts: false } })
  })

  it('hands a reconnect to that account only; a new connect to anyone', () => {
    const reconnect = start('whatsapp', null, 'acc1')
    answer(reconnect.state)
    expect(hasSignupResult('whatsapp', 'acc2')).toBe(false)
    expect(takeSignupResult('whatsapp', 'acc2')).toBeNull()
    expect(hasSignupResult('whatsapp', 'acc1')).toBe(true)

    const fresh = start()
    answer(fresh.state)
    expect(takeSignupResult('whatsapp', 'acc1')).toBeNull()
    expect(takeSignupResult('whatsapp', null)?.pending.state).toBe(fresh.state)
  })

  it("says when a login's result can only come back in its window's message", () => {
    const pending = start()
    // Nothing written here yet: storage isn't shared with the window, or not back
    expect(awaitsResultHere(pending.state)).toBe(true)
    expect(awaitsResultHere('another-state')).toBe(false)
    answer(pending.state)
    expect(awaitsResultHere(pending.state)).toBe(false)
    // Another tab took it
    clearPendingSignup()
    expect(awaitsResultHere(pending.state)).toBe(false)
  })

  it('without storage, only the message can come back', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked', 'SecurityError') })
    try {
      expect(awaitsResultHere('any')).toBe(true)
    } finally {
      vi.mocked(Storage.prototype.setItem).mockRestore()
    }
  })
})
