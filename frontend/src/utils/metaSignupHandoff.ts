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

/**
 * Getting a Meta login's code back to the dashboard when the window that
 * opened the login can no longer hear it.
 *
 * The login runs in a popup that lands on public/meta-oauth-callback.html,
 * which used to post the code to `window.opener` and close. On phones that
 * often fails: the browser reloads the dashboard while Facebook or the
 * WhatsApp app is in front, or Facebook's page cuts the popup off from its
 * opener. So the dashboard writes down what it started before opening the
 * popup, the callback page writes down what came back, and the dashboard
 * finishes from that whenever it next looks: on a message, a `storage` event,
 * coming back into view, or loading again.
 */

import type { SignupChannel } from '@/utils/metaSdk'

/** The callback page writes the same key; keep the two in step. */
export const SIGNUP_RESULT_KEY = 'cm.metaSignup.result'
/** The callback page reads this one too (for its way back); keep the two in step. */
const PENDING_KEY = 'cm.metaSignup.pending'

/** How long a login is waited for. Meta's window can take a while (the number is
 *  verified by SMS or call), and its code lasts about ten minutes once issued.
 *  The server keeps a login as long (RELAY_TTL_SECONDS in services/meta_signup_relay). */
export const SIGNUP_HANDOFF_TTL_MS = 30 * 60 * 1000

/** A login the dashboard started and has not finished. */
export interface PendingSignup {
  /** CSRF state: only a result echoing it is ours */
  state: string
  channel: SignupChannel
  /** The callback the code is bound to; the server trades the code against it */
  redirectUri: string
  /** Where the callback page sends someone whose dashboard can't hear it */
  returnTo: string
  /** The account being reconnected, if one is */
  accountId: string | null
  /** An extension's other way through WhatsApp's signup, with what was chosen for it */
  variant: Record<string, unknown> | null
  /** Messenger: through the business portfolio */
  viaBusiness?: boolean
  /** The server finishes it (see composables/useSignupHandoff): the page only asks how it went */
  onServer?: boolean
  startedAt: number
}

/** What the callback page wrote down. */
export interface SignupResult {
  state: string
  code: string | null
  error: string | null
}

const read = <T>(key: string): T | null => {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) as T : null
  } catch {
    // Unreadable or blocked storage: there is nothing to resume
    return null
  }
}

const remove = (key: string) => {
  try {
    localStorage.removeItem(key)
  } catch {
    // Blocked storage: nothing was written either
  }
}

const fresh = (startedAt: unknown, now = Date.now()) =>
  typeof startedAt === 'number' && now - startedAt >= 0 && now - startedAt < SIGNUP_HANDOFF_TTL_MS

/** A same-origin path to come back to, never another site ('//x' and '/\\x' are other sites). */
const safePath = (path: string) => (path.startsWith('/') && !['/', '\\'].includes(path.charAt(1)) ? path : '/')

// This page's own copy, for a browser that won't let it write things down
// (which keeps nothing past a reload: the server's `latest` covers that)
let kept: PendingSignup | null = null
// This page's last write of a login failed: storage is blocked here
let writeBlocked = false

/** Keep the login, in storage where the browser allows it. */
function keep(pending: PendingSignup) {
  kept = pending
  try {
    localStorage.setItem(PENDING_KEY, JSON.stringify(pending))
    writeBlocked = false
  } catch {
    // Storage blocked: the popup's message, or the server, is the way back
    writeBlocked = true
  }
}

/** Write down a login about to start, replacing any earlier one. */
export function startPendingSignup(details: Omit<PendingSignup, 'state' | 'startedAt' | 'returnTo'>): PendingSignup {
  const pending: PendingSignup = {
    ...details,
    state: crypto.randomUUID(),
    returnTo: safePath(window.location.pathname),
    startedAt: Date.now(),
  }
  remove(SIGNUP_RESULT_KEY)
  keep(pending)
  return pending
}

/** A login the server found for a page that kept nothing (a phone reloaded it). */
export function adoptPendingSignup(pending: PendingSignup) {
  keep(pending)
}

/** The server took the login on, to finish it whatever happens to this page. */
export function markPendingOnServer(state: string) {
  const pending = pendingSignup()
  if (pending?.state === state) keep({ ...pending, onServer: true })
}

/** The login still waiting to be finished, if one is and its code can still be used. */
export function pendingSignup(): PendingSignup | null {
  // Storage where it works: another tab may have finished it and cleared it
  // there. Known from the last write, so a read writes nothing (pages poll this)
  const pending = writeBlocked ? kept : read<PendingSignup>(PENDING_KEY)
  if (!pending || typeof pending.state !== 'string' || !fresh(pending.startedAt)) return null
  return pending
}

/**
 * Whether a login is for a dialog: any login of its channel for a new
 * connect (`accountId` null), else only one reconnecting that same account.
 * `accountId` undefined asks about any login of the channel.
 */
const isFor = (pending: PendingSignup, channel?: SignupChannel, accountId?: string | null) =>
  (!channel || pending.channel === channel) && (!accountId || pending.accountId === accountId)

/** The pending login, when it is for this dialog (`channel` and `accountId` as for hasSignupResult). */
export function pendingSignupFor(channel?: SignupChannel, accountId?: string | null): PendingSignup | null {
  const pending = pendingSignup()
  return pending && isFor(pending, channel, accountId) ? pending : null
}

/** Whether the pending login's result has come back and waits to be finished. */
export function hasSignupResult(channel?: SignupChannel, accountId?: string | null): boolean {
  const pending = pendingSignupFor(channel, accountId)
  return pending !== null && read<SignupResult>(SIGNUP_RESULT_KEY)?.state === pending.state
}

/** What came back for the login with this state, left where it is; null until it has. */
export function signupResultFor(state: string): SignupResult | null {
  const result = read<SignupResult>(SIGNUP_RESULT_KEY)
  return result?.state === state ? result : null
}

/** Forget what came back, keeping the login (the server finishes it). */
export function dropSignupResult() {
  remove(SIGNUP_RESULT_KEY)
}

/**
 * Take the pending login and its result, so nothing else finishes it again.
 * Null until the result is back, and for anyone else's state or account.
 */
export function takeSignupResult(
  channel: SignupChannel,
  accountId?: string | null,
): { pending: PendingSignup; result: SignupResult } | null {
  const pending = pendingSignupFor(channel, accountId)
  const result = read<SignupResult>(SIGNUP_RESULT_KEY)
  if (!pending || !result || result.state !== pending.state) return null
  clearPendingSignup()
  return { pending, result }
}

/**
 * Whether the login with this state is still written down here with nothing
 * back yet: the callback page wrote its result somewhere this page can't read
 * (storage blocked, or not shared with the popup), so its message is the way back.
 */
export function awaitsResultHere(state: string): boolean {
  if (!signupStorageWorks()) return true
  return pendingSignup()?.state === state && read<SignupResult>(SIGNUP_RESULT_KEY) === null
}

/** Whether this browser lets the page write things down. Without it only the
 *  popup's message brings a login back. */
export function signupStorageWorks(): boolean {
  try {
    localStorage.setItem(PENDING_KEY + '.probe', '1')
    localStorage.removeItem(PENDING_KEY + '.probe')
    return true
  } catch {
    return false
  }
}

/** Forget the login, finished or given up. */
export function clearPendingSignup() {
  kept = null
  writeBlocked = false
  remove(PENDING_KEY)
  remove(SIGNUP_RESULT_KEY)
}

/** Phones and tablets, where the login's window most often loses its way back. */
export const isTouchDevice = (): boolean =>
  typeof window.matchMedia === 'function' && window.matchMedia('(hover: none) and (pointer: coarse)').matches

/** What an extension chose for a WhatsApp signup that came back while the page
 *  wasn't listening, so it can restore it before the signup is finished.
 *  `accountId`: the account the dialog reconnects, as for hasSignupResult. */
export function resumedSignupVariant(accountId: string | null = null): Record<string, unknown> | null {
  return hasSignupResult('whatsapp', accountId) ? pendingSignup()?.variant ?? null : null
}
