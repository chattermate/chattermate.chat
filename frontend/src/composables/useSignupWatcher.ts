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
 * App-wide, for one-click Meta logins the server finishes: the person may be
 * on any page by the time it ends, or the app may have spent it in the
 * background (a phone hands Facebook the screen). Asks the server now and
 * then while a login is pending, and as soon as the app is in front again,
 * then says how it ended. A login that needs the person (Messenger's Page to
 * pick, or one this browser must finish itself) offers the way to its dialog,
 * until it ends, which it keeps asking the server about. Put away, that offer
 * comes back once the app was in the background and is in front again (or on
 * the next page), not on every look.
 *
 * The page the dialogs open from follows its logins itself
 * (useResumedSignupDialog), so this waits while it is mounted.
 */

import { onBeforeUnmount, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { signupsFollowedOnPage } from '@/composables/useResumedSignupDialog'
import { SERVER_POLL_MS } from '@/composables/useSignupHandoff'
import { channelLabel } from '@/utils/channelGlyphs'
import { clearPendingSignup, pendingSignup, signupResultFor, type PendingSignup } from '@/utils/metaSignupHandoff'
import { onPageReturn } from '@/utils/pageReturn'

/** What the watcher asks of the server about a login. */
export interface SignupWatchServer {
  /** How it is going; null once the server doesn't keep it */
  status: (state: string) => Promise<{ status: string; error?: string } | null>
  /** Done with it: the server stops offering it */
  forget: (state: string) => Promise<void>
}

export function useSignupWatcher(server: SignupWatchServer) {
  const router = useRouter()
  let asking = false
  let timer: number | undefined
  // Logins already told about, or that the server doesn't keep
  const settled = new Set<string>()
  // The login whose way to its dialog is offered now, and ones the person put away
  let offered: string | null = null
  const putAway = new Set<string>()

  /** One offer per login (the same id replaces it, here or from the next page's watcher). */
  const offerId = (state: string) => `meta-signup-${state}`

  const withdraw = () => {
    const state = offered
    offered = null
    if (state) toast.dismiss(offerId(state))
  }

  const finishInDialog = (pending: PendingSignup, message: string) => {
    offered = pending.state
    toast(message, {
      id: offerId(pending.state),
      action: { label: 'Continue', onClick: () => void router.push(pending.returnTo) },
      duration: Infinity,
      closeButton: true,
      onDismiss: () => {
        if (offered !== pending.state) return
        offered = null
        putAway.add(pending.state)
      },
    })
  }

  /** Offers the way to its dialog, unless that is on screen already. */
  const offer = (pending: PendingSignup, message: string) => {
    if (offered !== pending.state) finishInDialog(pending, message)
  }

  const ended = (pending: PendingSignup) => {
    settled.add(pending.state)
    clearPendingSignup()
    void server.forget(pending.state).catch(() => undefined)
  }

  const check = async () => {
    // A page that follows its logins itself opens their dialog: no offer beside it
    if (signupsFollowedOnPage()) withdraw()
    if (asking || signupsFollowedOnPage() || document.visibilityState !== 'visible') return
    const pending = pendingSignup()
    // Ended, or another login took its place: nothing to offer for it any more
    if (offered && offered !== pending?.state) withdraw()
    if (!pending || settled.has(pending.state) || putAway.has(pending.state)) return
    const label = channelLabel(pending.channel)
    // The server first, even for a login not marked as its: the page may have
    // left before it heard the server took it on
    asking = true
    let found: Awaited<ReturnType<SignupWatchServer['status']>>
    try {
      found = await server.status(pending.state)
    } catch {
      // Unreachable for now: asked again on the next tick
      return
    } finally {
      asking = false
    }
    if (pendingSignup()?.state !== pending.state || settled.has(pending.state)) return
    if (found === null) {
      // Not the server's: what came back here is for this browser to finish
      if (signupResultFor(pending.state)) offer(pending, `Finish connecting ${label}`)
      else {
        withdraw()
        settled.add(pending.state)
      }
    } else if (found.status === 'connected') {
      withdraw()
      ended(pending)
      toast.success(`${label} connected`)
    } else if (found.status === 'failed') {
      withdraw()
      ended(pending)
      toast.error(`${label} wasn't connected`, { description: found.error })
    } else if (found.status === 'pick_page') {
      offer(pending, `Choose your Page to finish connecting ${label}`)
    } else if (found.status === 'pick_number') {
      offer(pending, `Choose your number to finish connecting ${label}`)
    }
  }

  // In the background (another app in front): an offer put away is made
  // again once the app is back, not each time a computer's window is focused
  const onHidden = () => {
    if (document.visibilityState === 'hidden') putAway.clear()
  }

  let stopReturns = () => {}
  onMounted(() => {
    timer = window.setInterval(() => void check(), SERVER_POLL_MS)
    document.addEventListener('visibilitychange', onHidden)
    stopReturns = onPageReturn(() => void check())
    void check()
  })
  onBeforeUnmount(() => {
    window.clearInterval(timer)
    document.removeEventListener('visibilitychange', onHidden)
    stopReturns()
    withdraw()
  })

  return { check }
}
