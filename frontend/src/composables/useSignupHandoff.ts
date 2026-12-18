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
 * A Meta login in our own popup, and how it comes back.
 *
 * With a `server` (as every page that offers it passes), the login is
 * registered there as the popup opens. Meta's window lands on our callback
 * page, which hands the code to the server; the server redeems it at once and
 * keeps how it went (see backend services/meta_signup_finish). This page only
 * asks: now and then while it is in view, and at once when something comes
 * back here (the popup's message, the `storage` event its write raises, the
 * page coming back into view). Whatever it hears it passes on, in case the
 * callback page's own delivery didn't make it. So nothing depends on this page
 * surviving, on its storage, or on the popup reaching it: a reloaded page, or
 * one opened again later, finds the login with the server.
 *
 * Without a server, or when it couldn't take the login on, the page finishes
 * the login itself from whichever of those reaches it first (see
 * utils/metaSignupHandoff), so the code is spent once.
 */

import { onBeforeUnmount, onMounted, ref } from 'vue'
import { onPageReturn } from '@/utils/pageReturn'
import { META_OAUTH_CALLBACK_PATH, openLoginPopup, type ServerSignupSession, type SignupChannel } from '@/utils/metaSdk'
import {
  SIGNUP_HANDOFF_TTL_MS,
  SIGNUP_RESULT_KEY,
  adoptPendingSignup,
  awaitsResultHere,
  clearPendingSignup,
  hasSignupResult,
  dropSignupResult,
  markPendingOnServer,
  pendingSignupFor,
  signupResultFor,
  signupStorageWorks,
  startPendingSignup,
  takeSignupResult,
  type PendingSignup,
  type SignupResult,
} from '@/utils/metaSignupHandoff'

/** How often to look whether the popup was closed */
const POPUP_POLL_MS = 500
/** How often to ask the server while a login is under way and this page in view */
export const SERVER_POLL_MS = 3000

export const POPUP_BLOCKED = 'Popup blocked — allow pop-ups for this site and try again'

type StartDetails = Pick<PendingSignup, 'accountId' | 'variant' | 'viaBusiness'>

/** How the server says a login is going; any other status is its end. */
export interface ServerSignupStatus {
  status: string
}

/** Run a call to the server whose failure changes nothing here. */
const quietly = (call: () => unknown): Promise<unknown> => Promise.resolve().then(call).catch(() => undefined)

/** Meta's window is still open, or its code is being redeemed. */
const UNDER_WAY = ['waiting', 'finishing']

/** The server that finishes a login whatever happens to the page. */
export interface SignupServer<S extends ServerSignupStatus = ServerSignupStatus> {
  /** Take the login on as it starts; rejects when it can't (the page then finishes it itself) */
  register: (pending: PendingSignup) => Promise<unknown>
  /** How it is going; null once the server doesn't keep it */
  status: (state: string) => Promise<S | null>
  /** What came back to this page from Meta's window */
  deliver: (state: string, result: Pick<SignupResult, 'code' | 'error'>) => Promise<unknown>
  /** What Meta's window said about the WhatsApp number it set up */
  tell?: (state: string, session: ServerSignupSession) => Promise<unknown>
  /** How it went has been shown */
  forget: (state: string) => Promise<unknown>
  /** The last login this person started, for a page that kept nothing (reloaded where storage is blocked) */
  latest?: () => Promise<PendingSignup | null>
}

export interface SignupHandoffOptions<S extends ServerSignupStatus> {
  /** False while the page can't finish yet (an extension still restoring its choice) */
  ready?: () => boolean
  /** The account this dialog reconnects: another account's login is left for its own dialog */
  accountId?: string | null
  server?: SignupServer<S>
  /** The server's word on how a login ended */
  settled?: (pending: PendingSignup, outcome: S) => void | Promise<void>
  /** The popup closed and this page is in front again with nothing back from
   *  it (Back on Meta's last page closes a phone's tab before it sends any).
   *  Whatever comes back later is still finished. */
  nothingBack?: () => void
  /** Only one page shows at a time (a phone): a page that reloaded while its
   *  login was under way and is in front again has left Meta's window, so a
   *  login still waiting then has had nothing back either */
  onePageAtATime?: boolean
}

/** A login the server took on for this page, once it says so. */
interface ServerLogin {
  pending: PendingSignup
  registered: Promise<boolean>
}

export function useSignupHandoff<S extends ServerSignupStatus = ServerSignupStatus>(
  channel: SignupChannel,
  finish: (pending: PendingSignup, result: SignupResult) => Promise<void>,
  { ready = () => true, accountId = null, server, settled, nothingBack, onePageAtATime = false }: SignupHandoffOptions<S> = {},
) {
  /** Our popup is open and nothing has come back from it yet */
  const waiting = ref(false)
  /** The login's code is back and being redeemed */
  const finishing = ref(false)
  // This page is finishing a login itself
  let finishingHere = false
  let closedTimer: number | undefined
  let serverTimer: number | undefined
  // A question to the server is in flight
  let asking = false
  // The last question to the server went unanswered: it may have heard what this page hasn't
  let unanswered = false
  // The last login finished, so a late answer for it is never finished again
  let finishedState: string | null = null
  // The login this page started, for when its result can't be read here and
  // only the popup's message comes back
  let started: PendingSignup | null = null
  // The login the server finishes for this page
  let onServer: ServerLogin | null = null
  // What came back here that the server couldn't be handed yet
  let undelivered: { state: string; result: Pick<SignupResult, 'code' | 'error'> } | null = null
  // The popup reads as closed: the waiting ends once this page is in front
  let popupGone = false
  // Following a login started before this page loaded, whose window can't be
  // watched from here: whether it has nothing back is still to be said
  let unwatched = false

  const isForThisPage = (pending: PendingSignup) =>
    pending.channel === channel && (!accountId || pending.accountId === accountId)

  const stopWatching = () => {
    window.clearInterval(closedTimer)
    closedTimer = undefined
  }

  const stopAskingServer = () => {
    window.clearInterval(serverTimer)
    serverTimer = undefined
  }

  /** The end of a login, however it ended. */
  const done = (state: string) => {
    finishedState = state
    if (pendingSignupFor(channel, accountId)?.state === state) clearPendingSignup()
    if (onServer?.pending.state === state) onServer = null
    if (undelivered?.state === state) undelivered = null
    if (started?.state === state) started = null
    unwatched = false
    stopWatching()
    stopAskingServer()
    waiting.value = false
    finishing.value = false
  }

  /** Ask the server how its login is going, and act on its end. */
  const askServer = async (login: ServerLogin) => {
    if (!server || asking || login.pending.state === finishedState || !(await login.registered)) return
    asking = true
    let found: S | null
    try {
      found = await server.status(login.pending.state)
      unanswered = false
    } catch {
      // Unreachable for now: the next look asks again
      unanswered = true
      return
    } finally {
      asking = false
    }
    if (login.pending.state === finishedState) return
    if (!found) {
      // No longer kept: its code has run out
      done(login.pending.state)
      return
    }
    if (UNDER_WAY.includes(found.status)) {
      if (found.status === 'finishing') {
        unwatched = false
        finishing.value = true
        waiting.value = false
      } else if (unwatched && document.visibilityState === 'visible' && !resultHere(login.pending)
        && undelivered?.state !== login.pending.state) {
        // Left Meta's window with nothing sent back; it is still finished if something comes
        unwatched = false
        nothingBack?.()
      } else if (undelivered?.state === login.pending.state) {
        // It never got what came back here: hand it over again
        await deliver(login.pending.state, undelivered.result)
      }
      return
    }
    done(login.pending.state)
    void quietly(() => server.forget(login.pending.state))
    await settled?.(login.pending, found)
  }

  /** Ask the server now and then until its login ends or its code has run
   *  out: a popup cut off from us reads as closed while it is still open,
   *  and a page that reloaded hears nothing else. Only while in view. */
  const followOnServer = (login: ServerLogin) => {
    onServer = login
    stopAskingServer()
    // Not taken on: the page finishes it itself (kept, so it isn't offered again)
    void login.registered.then((taken) => {
      if (!taken && onServer === login) stopAskingServer()
    })
    serverTimer = window.setInterval(() => {
      // Its code has run out: nothing more will come of it
      if (Date.now() - login.pending.startedAt >= SIGNUP_HANDOFF_TTL_MS) done(login.pending.state)
      else if (document.visibilityState === 'visible') void askServer(login)
    }, SERVER_POLL_MS)
    void askServer(login)
  }

  /** Hand the server what came back here; kept until it has it. */
  const deliver = async (state: string, result: Pick<SignupResult, 'code' | 'error'>) => {
    try {
      await server?.deliver(state, result)
    } catch {
      undelivered = { state, result }
      return
    }
    if (undelivered?.state === state) undelivered = null
    // Written down here: the server has it now
    if (signupResultFor(state)) dropSignupResult()
  }

  /** Something came back here: pass it on to the server, which keeps the first it gets. */
  const passOn = async (login: ServerLogin, result: Pick<SignupResult, 'code' | 'error'>) => {
    if (result.code) {
      finishing.value = true
      waiting.value = false
    }
    // The callback page delivers it too; asking says how it went
    await deliver(login.pending.state, result)
    await askServer(login)
  }

  /** What came back from the popup for a login, read here (written down, or
   *  else its message where that can't be read), without taking it. */
  const resultHere = (pending: PendingSignup, message?: SignupResult): Pick<SignupResult, 'code' | 'error'> | null => {
    if (message?.state === pending.state) return { code: message.code ?? null, error: message.error ?? null }
    const written = signupResultFor(pending.state)
    return written ? { code: written.code ?? null, error: written.error ?? null } : null
  }

  /** The login the server finishes for this page, when it took it on. */
  const serverLogin = async (): Promise<ServerLogin | null> => {
    if (!server) return null
    if (onServer) return (await onServer.registered) ? onServer : null
    const pending = pendingSignupFor(channel, accountId)
    if (!pending) return null
    if (pending.onServer) return { pending, registered: Promise.resolve(true) }
    // Kept before the server answered (the page reloaded meanwhile): it may
    // have the login anyway, and then must be the only one to redeem its code
    onServer = { pending, registered: takeUp(pending) }
    return (await onServer.registered) ? onServer : null
  }

  /** Whether the server has, or now takes on, a login this page kept. */
  const takeUp = async (pending: PendingSignup): Promise<boolean> => {
    let known: S | null = null
    try {
      known = await server!.status(pending.state)
      unanswered = false
    } catch {
      unanswered = true
      return false
    }
    if (known) {
      markPendingOnServer(pending.state)
      return true
    }
    // Registered again only as it was: a variant's name isn't kept with it
    return pending.variant ? false : register(pending)
  }

  /** A login has come back, or might have: have it finished. */
  const resume = async (message?: SignupResult) => {
    const login = await serverLogin()
    if (login) {
      const result = resultHere(login.pending, message)
      if (result) {
        await passOn(login, result)
      } else {
        await askServer(login)
      }
      return
    }
    await finishHere(message)
  }

  /** Finish a login whose result has come back, if one has: written down,
   *  or else (where that can't be read) in the popup's `message`. */
  const finishHere = async (message?: SignupResult) => {
    if (finishingHere || !ready()) return
    const taken = hasSignupResult(channel, accountId) ? takeSignupResult(channel, accountId) : fromMessage(message)
    if (!taken || taken.pending.state === finishedState) return
    finishingHere = true
    done(taken.pending.state)
    try {
      await finish(taken.pending, taken.result)
    } finally {
      finishingHere = false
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

  /** Stop waiting, unless a result has come back meanwhile; say so when none has. */
  const giveUp = () => {
    unanswered = false
    void resume().finally(() => {
      // Still waiting: neither this page nor the server (when it answered) has heard from it
      if (waiting.value && !unanswered) nothingBack?.()
      waiting.value = false
    })
  }

  /** The person went back in the dialog: it no longer waits on Meta's window.
   *  The login goes on: what comes back from it is still finished, and the
   *  server still finishes one it took on (shown here as it finishes). */
  const stopWaiting = () => {
    stopWatching()
    waiting.value = false
  }

  /** Have the server take the login on, keeping on the login that it did. */
  const register = (pending: PendingSignup): Promise<boolean> => {
    if (!server) return Promise.resolve(false)
    let asked: Promise<unknown>
    try {
      asked = Promise.resolve(server.register(pending))
    } catch (error) {
      // A throw as much as a refusal: the popup is already open
      asked = Promise.reject(error)
    }
    return asked.then(() => {
      markPendingOnServer(pending.state)
      return true
    }, () => false)
  }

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
    unwatched = false
    finishedState = null
    finishing.value = false
    // Before anything can come back to it; the page finishes it itself if it can't
    const login = { pending, registered: register(pending) }
    if (server) onServer = login
    // No window: blocked, or (some in-app browsers) the login replaced this
    // page or opened in another browser instead. The login stays for those,
    // so it is finished when the page loads again or comes back into view; a
    // new start replaces it. Nothing to wait for here, so no asking meanwhile
    if (!popup) return false
    if (server) followOnServer(login)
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

  /** Meta's window named the WhatsApp number it set up: the server finishes with it. */
  const tell = async (session: ServerSignupSession) => {
    const login = await serverLogin()
    if (login) await quietly(() => server?.tell?.(login.pending.state, session))
  }

  /** A login this page (or a reload of it) started, kept by the server. */
  const followKnownLogin = async () => {
    if (!server) return
    const pending = pendingSignupFor(channel, accountId)
    unwatched = onePageAtATime && !started
    if (pending?.onServer) {
      followOnServer({ pending, registered: Promise.resolve(true) })
      return
    }
    if (pending) {
      const login = await serverLogin()
      if (login) followOnServer(login)
      return
    }
    // Nothing kept here because nothing can be (storage blocked): the server
    // knows this person's last one
    if (!server.latest || signupStorageWorks()) return
    const found = await server.latest().catch(() => null)
    if (!found || !isForThisPage(found) || onServer || found.state === finishedState) return
    adoptPendingSignup({ ...found, onServer: true })
    followOnServer({ pending: found, registered: Promise.resolve(true) })
  }

  const onMessage = (event: MessageEvent) => {
    // The callback page is same-origin, so anything else is not our reply
    if (event.origin === window.location.origin && event.data?.source === 'meta-oauth') void resume(event.data)
  }
  const onStorage = (event: StorageEvent) => {
    if (event.key === SIGNUP_RESULT_KEY && event.newValue) void resume()
  }
  // In front again (a phone may have frozen it meanwhile): what came back, or the server's word
  const onReturn = () => {
    if (popupGone && waiting.value) giveUp()
    else void resume()
    // Only while following it there (a login it refused is finished here)
    if (onServer && serverTimer !== undefined) void askServer(onServer)
  }
  let stopReturns = () => {}

  onMounted(() => {
    window.addEventListener('message', onMessage)
    window.addEventListener('storage', onStorage)
    stopReturns = onPageReturn(onReturn)
    // A login started before this page loaded (a phone reloaded it)
    void followKnownLogin()
    void resume()
  })

  onBeforeUnmount(() => {
    stopWatching()
    stopAskingServer()
    window.removeEventListener('message', onMessage)
    window.removeEventListener('storage', onStorage)
    stopReturns()
  })

  return { start, resume, tell, stopWaiting, waiting, finishing }
}
