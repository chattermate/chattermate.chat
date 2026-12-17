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

// Meta's login popup, answered the way public/meta-oauth-callback.html does:
// the result written down, then a message to the opener. A phone that cut the
// popup off from the dashboard only raises the `storage` event the write
// causes in other windows. Clears the handoff first, so one test's login
// never finishes in another.
import { vi } from 'vitest'
import { SIGNUP_RESULT_KEY, clearPendingSignup } from '@/utils/metaSignupHandoff'

export interface LoginAnswer {
  code?: string | null
  error?: string | null
  /** How this page hears of it: the callback page's message (default), only
   *  the `storage` event (the popup was cut off), or not at all (reloaded) */
  reaches?: 'message' | 'storage' | 'nothing'
  /** Nothing comes back while the test looks (the person is still in Meta's window) */
  hold?: boolean
}

/** Write down what the callback page would, for the login with this state. */
export function answerLogin(state: string | null, { code = null, error = null, reaches = 'message' }: LoginAnswer) {
  const written = JSON.stringify({ state, code, error })
  let stored = true
  try {
    localStorage.setItem(SIGNUP_RESULT_KEY, written)
  } catch {
    // Storage blocked: the message below is the only way back
    stored = false
  }
  // jsdom raises no storage event in the window that wrote; the popup is another window
  if (reaches !== 'nothing' && stored) window.dispatchEvent(new StorageEvent('storage', { key: SIGNUP_RESULT_KEY, newValue: written }))
  if (reaches === 'message') {
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state, code, error } }))
  }
}

export function fakeMetaLogin(answer: LoginAnswer = { code: 'login-code' }) {
  clearPendingSignup()
  const urls: URL[] = []
  const popup = { closed: false, close: vi.fn() }
  const open = vi.spyOn(window, 'open').mockImplementation((url?: string | URL) => {
    const opened = new URL(String(url))
    urls.push(opened)
    if (!answer.hold) {
      // After the click handler, like a real redirect
      queueMicrotask(() => answerLogin(opened.searchParams.get('state'), answer))
    }
    return popup as unknown as Window
  })
  return {
    urls,
    open,
    popup,
    /** The next login answers this way */
    answer: (next: LoginAnswer) => { answer = next },
  }
}
