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
 * A Meta login in our own popup, finished from whatever reaches this page
 * first: the callback page's message, the `storage` event its write raises,
 * the page coming back into view, or the page loading again with the result
 * already waiting (see utils/metaSignupHandoff). Whichever comes first takes
 * the result, so the code is spent once.
 *
 * A page that can hear none of those (framed inside another site, so it reads
 * another localStorage than the callback page; or the login opened in another
 * browser) passes `server`: the login is registered there as it starts, the
 * callback page leaves its result there too, and this page asks for it when it
 * looks (see backend services/meta_signup_relay).
 */

import { onBeforeUnmount, onMounted, ref } from 'vue'
import { META_OAUTH_CALLBACK_PATH, openLoginPopup, type SignupChannel } from '@/utils/metaSdk'
import {
  SIGNUP_HANDOFF_TTL_MS,
  SIGNUP_RESULT_KEY,
  awaitsResultHere,
  clearPendingSignup,
  hasSignupResult,
  pendingSignupFor,
  startPendingSignup,
  takeSignupResult,
  type PendingSignup,
  type SignupResult,
} from '@/utils/metaSignupHandoff'

/** How often to look whether the popup was closed */
const POPUP_POLL_MS = 500
/** How often to ask the server while a login is pending and this page in view */
export const SERVER_POLL_MS = 3000

export const POPUP_BLOCKED = 'Popup blocked — allow pop-ups for this site and try again'

type StartDetails = Pick<PendingSignup, 'accountId' | 'variant' | 'viaBusiness'>

/** The server's way back, for a page that can't hear the login in the browser. */
export interface SignupServer {
  /** Note the login as it starts, so its result is kept for this page */
  register: (state: string) => Promise<unknown>
  /** The login's result once the server has it (taken: it is not handed out again), else null */
  take: (state: string) => Promise<Pick<SignupResult, 'code' | 'error'> | null>
}

export interface SignupHandoffOptions {
  /** False while the page can't finish yet (an extension still restoring its choice) */
  ready?: () => boolean
  /** The account this dialog reconnects: another account's login is left for its own dialog */
  accountId?: string | null
  server?: SignupServer
}

export function useSignupHandoff(
  channel: SignupChannel,
  finish: (pending: PendingSignup, result: SignupResult) => Promise<void>,
  { ready = () => true, accountId = null, server }: SignupHandoffOptions = {},
) {
  /** Our popup is open and nothing has come back from it yet */
  const waiting = ref(false)
  let finishing = false
  let closedTimer: number | undefined
  let serverTimer: number | undefined
  // A question to the server is in flight
  let asking = false
  // The last login finished, so a late answer for it is never finished again
  let finishedState: string | null = null
  // The login this page started, for when its result can't be read here and
  // only the popup's message comes back
  let started: PendingSignup | null = null
  // The popup reads as closed: the waiting ends once this page is in front
  let popupGone = false

  const stopWatching = () => {
    window.clearInterval(closedTimer)
    closedTimer = undefined
  }

  const stopAskingServer = () => {
    window.clearInterval(serverTimer)
    serverTimer = undefined
  }

  /** Ask the server now and then until the login is finished or its code has
   *  run out: a popup cut off from us reads as closed while it is still open,
   *  and a page that reloaded hears nothing else. Only while in view. */
  const askServerUntil = (startedAt: number) => {
    stopAskingServer()
    if (!server) return
    serverTimer = window.setInterval(() => {
      if (Date.now() - startedAt >= SIGNUP_HANDOFF_TTL_MS) stopAskingServer()
      else if (document.visibilityState === 'visible') void resume()
    }, SERVER_POLL_MS)
  }

  /** Finish a login whose result has come back, if one has: written down,
   *  or else (where that can't be read) in the popup's `message`, or else
   *  with the server. */
  const resume = async (message?: SignupResult) => {
    if (finishing || !ready()) return
    const taken = (hasSignupResult(channel, accountId) ? takeSignupResult(channel, accountId) : fromMessage(message))
      ?? await fromServer()
    // Another way back finished it while the server was asked
    if (!taken || finishing || taken.pending.state === finishedState) return
    finishing = true
    finishedState = taken.pending.state
    started = null
    stopWatching()
    stopAskingServer()
    try {
      await finish(taken.pending, taken.result)
    } finally {
      finishing = false
      waiting.value = false
    }
  }

  /** The popup's message, when it answers the login this page started and
   *  its written-down result can't be read here (else that is the one to take,
   *  once: another tab may have finished it already). */
  const fromMessage = (message?: SignupResult): { pending: PendingSignup; result: SignupResult } | null => {
    if (!message || !started || message.state !== started.state || !awaitsResultHere(started.state)) return null
    clearPendingSignup()
    return { pending: started, result: { state: message.state, code: message.code ?? null, error: message.error ?? null } }
  }

  /** The login's result from the server, when this page passed one and it has it. */
  const fromServer = async (): Promise<{ pending: PendingSignup; result: SignupResult } | null> => {
    const login = started ?? pendingSignupFor(channel, accountId)
    if (!server || !login || asking || login.state === finishedState) return null
    asking = true
    try {
      const found = await server.take(login.state)
      if (!found) return null
      if (pendingSignupFor(channel, accountId)?.state === login.state) clearPendingSignup()
      return { pending: login, result: { state: login.state, code: found.code ?? null, error: found.error ?? null } }
    } catch {
      // Unreachable for now: the next look asks again
      return null
    } finally {
      asking = false
    }
  }

  /** Stop waiting, unless a result has come back meanwhile. */
  const giveUp = () => void resume().finally(() => { if (!finishing) waiting.value = false })

  /**
   * Open the login and wait for it. Must run synchronously in the click
   * handler, or the browser blocks the popup. Returns false when it was blocked.
   */
  const start = (buildUrl: (state: string, redirectUri: string) => string, details: StartDetails): boolean => {
    const pending = startPendingSignup({
      channel,
      redirectUri: window.location.origin + META_OAUTH_CALLBACK_PATH,
      ...details,
    })
    const popup = openLoginPopup(buildUrl(pending.state, pending.redirectUri))
    started = pending
    // Before anything can come back to it; a failure leaves the browser's ways
    server?.register(pending.state).catch(() => undefined)
    // No window: blocked, or (some in-app browsers) the login replaced this
    // page or opened in another browser instead. The login stays for those,
    // so the page finishes it when it loads again or comes back into view; a
    // new start replaces it. Nothing to wait for here, so no asking meanwhile
    if (!popup) return false
    askServerUntil(pending.startedAt)
    waiting.value = true
    popupGone = false
    stopWatching()
    // A popup Facebook's page cut off from us reads as closed while it is
    // still open in front. So the waiting stops only once this page is in
    // front again (now, or when it next is); a result that comes back later
    // is still finished
    closedTimer = window.setInterval(() => {
      if (!popup.closed) return
      stopWatching()
      popupGone = true
      if (document.hasFocus()) giveUp()
    }, POPUP_POLL_MS)
    return true
  }

  const onMessage = (event: MessageEvent) => {
    // The callback page is same-origin, so anything else is not our reply
    if (event.origin === window.location.origin && event.data?.source === 'meta-oauth') void resume(event.data)
  }
  const onStorage = (event: StorageEvent) => {
    if (event.key === SIGNUP_RESULT_KEY && event.newValue) void resume()
  }
  const onVisible = () => {
    if (document.visibilityState !== 'visible') return
    if (popupGone && waiting.value) giveUp()
    else void resume()
  }

  onMounted(() => {
    window.addEventListener('message', onMessage)
    window.addEventListener('storage', onStorage)
    window.addEventListener('focus', onVisible)
    document.addEventListener('visibilitychange', onVisible)
    // A login started before this page loaded (a phone reloaded it)
    const pending = server ? pendingSignupFor(channel, accountId) : null
    if (pending) askServerUntil(pending.startedAt)
    void resume()
  })

  onBeforeUnmount(() => {
    stopWatching()
    stopAskingServer()
    window.removeEventListener('message', onMessage)
    window.removeEventListener('storage', onStorage)
    window.removeEventListener('focus', onVisible)
    document.removeEventListener('visibilitychange', onVisible)
  })

  return { start, resume, waiting }
}
