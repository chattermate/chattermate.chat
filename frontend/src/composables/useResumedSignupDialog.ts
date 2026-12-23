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
 * For the page the connect dialogs open from: when a Meta login comes back
 * while its dialog isn't open, open that dialog again so it can see it
 * through. The login may have come back here (a phone reloaded the page while
 * Facebook or WhatsApp was in front), or the server may have it: it finishes
 * our own popup's logins, and the dialog was closed or the page opened again
 * meanwhile. The dialog itself finishes it, or shows how it went
 * (useSignupHandoff).
 *
 * Only the tab in front does: another tab on this page must not open a dialog
 * and race the first for a code Meta takes once.
 */

import { onBeforeUnmount, onMounted } from 'vue'
import { SERVER_POLL_MS } from '@/composables/useSignupHandoff'
import { onPageReturn } from '@/utils/pageReturn'
import {
  SIGNUP_RESULT_KEY,
  adoptPendingSignup,
  hasSignupResult,
  pendingSignup,
  signupStorageWorks,
  type PendingSignup,
} from '@/utils/metaSignupHandoff'

/** Where the server keeps the logins it finishes. */
export interface SignupsOnServer {
  /** How a login is going: 'waiting' while Meta's window is open; null once not kept */
  status: (state: string) => Promise<{ status: string } | null>
  /** The person's last login and how it is going, for a page that kept nothing */
  latest: () => Promise<{ pending: PendingSignup; status: string } | null>
}

const WAITING = 'waiting'

// Pages mounted now that see their logins through (the app-wide watcher,
// useSignupWatcher, leaves them to it)
let followingPages = 0

/** Whether a page that opens the connect dialogs is mounted and follows logins itself. */
export const signupsFollowedOnPage = (): boolean => followingPages > 0

export function useResumedSignupDialog(
  open: (pending: PendingSignup) => void,
  /** A Meta dialog is open already, and finishes it itself */
  isOpen: () => boolean,
  server?: SignupsOnServer,
  /** Also open, once, on a login still waiting on Meta's window: where only
   *  one page shows at a time (a phone), being in front means it was left
   *  without sending anything back, and the dialog says so */
  openWhileWaiting: (pending: PendingSignup) => boolean = () => false,
) {
  // Not before the page knows its accounts: a reconnect reopens on its account
  let loaded = false
  let asking = false
  let timer: number | undefined
  // Logins the server said it doesn't keep: never taken on, or run out
  const notKept = new Set<string>()
  // Logins opened while still waiting: not again, though their end still opens it
  const openedWaiting = new Set<string>()

  const inFront = () => loaded && !isOpen() && document.visibilityState === 'visible'

  /** One question to the server at a time; undefined when it can't answer now. */
  const ask = async <T>(question: () => Promise<T>): Promise<T | undefined> => {
    if (asking) return undefined
    asking = true
    try {
      return await question()
    } catch {
      return undefined
    } finally {
      asking = false
    }
  }

  /** Meta's window is done with it: the server has its code, or how it went. */
  const doneWithMeta = (found: { status: string } | null | undefined): boolean => !!found && found.status !== WAITING

  const check = async (askForLatest = false) => {
    if (!inFront()) return
    const pending = pendingSignup()
    if (pending && hasSignupResult(pending.channel)) {
      open(pending)
      return
    }
    if (!server) return
    // Asked though not marked as on the server: it may have taken it on as
    // the page reloaded
    if (pending) {
      if (notKept.has(pending.state)) return
      const found = await ask(() => server.status(pending.state))
      if (found === null) notKept.add(pending.state)
      else if (doneWithMeta(found) && inFront()) open(pending)
      else if (found && !openedWaiting.has(pending.state) && openWhileWaiting(pending) && inFront()) {
        openedWaiting.add(pending.state)
        open(pending)
      }
      return
    }
    // Nothing kept here because nothing can be (storage blocked): a page that
    // keeps its logins never takes up one another tab or device started
    if (pending || !askForLatest || signupStorageWorks()) return
    const found = await ask(() => server.latest())
    if (found && doneWithMeta(found) && inFront()) {
      adoptPendingSignup(found.pending)
      open(found.pending)
    }
  }

  const onStorage = (event: StorageEvent) => {
    if (event.key === SIGNUP_RESULT_KEY && event.newValue) void check()
  }
  // This tab wrote nothing, so no storage event: the dialog was closed while
  // its popup was open, and the popup's message is what comes back
  const onMessage = (event: MessageEvent) => {
    if (event.origin === window.location.origin && event.data?.source === 'meta-oauth') void check()
  }
  const onReturn = () => void check(true)
  let stopReturns = () => {}

  // From setup on: the layout inside this page (and its watcher) mounts first
  followingPages += 1
  onMounted(() => {
    window.addEventListener('storage', onStorage)
    window.addEventListener('message', onMessage)
    stopReturns = onPageReturn(onReturn)
    // A login the server finishes while its dialog is closed
    if (server) timer = window.setInterval(() => void check(), SERVER_POLL_MS)
  })
  onBeforeUnmount(() => {
    followingPages -= 1
    window.clearInterval(timer)
    window.removeEventListener('storage', onStorage)
    window.removeEventListener('message', onMessage)
    stopReturns()
  })

  /** The page has loaded its accounts: look now, and whenever a result lands. */
  const accountsLoaded = () => {
    loaded = true
    void check(true)
  }

  return { accountsLoaded }
}
