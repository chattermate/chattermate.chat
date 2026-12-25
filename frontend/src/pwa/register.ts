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

import { registerSW } from 'virtual:pwa-register'
import { activateNewestWorker } from './applyUpdate'
import { activates, within } from './workerState'

// Never register inside the Shopify admin iframe or on /shopify/* routes —
// the embedded app has its own lifecycle and must not install an app shell.
export const isShopifyEmbedded = (): boolean => {
  try {
    return window.top !== window.self || window.location.pathname.startsWith('/shopify')
  } catch {
    return true
  }
}

/**
 * How long an update may take before the user is offered another try: longer
 * than applyUpdate waits for a newer worker to install, so only a worker that
 * fails to activate, or one held back by a long request, gets here.
 */
const UPDATE_STALLED_MS = 60000

type SkipWaiting = (reloadPage?: boolean) => Promise<void>

/**
 * Whether an update prompt is up. registerSW calls onNeedRefresh for every new
 * worker it sees — and twice for one installed by another tab (`installed`
 * then `waiting`). A tab left open across several deploys, or woken after a
 * gap, stacked one toast per call, and closing one left the rest. One prompt
 * covers them all: Reload activates whichever worker is waiting now.
 * 'reloading' keeps it closed while the page is about to refresh.
 */
let updatePrompt: 'none' | 'showing' | 'reloading' = 'none'

let reloadStarted = false

/**
 * Two signals report the takeover (registerSW's `controlling` listener and the
 * worker's own state); a second reload would restart the first.
 */
function reloadPage() {
  if (reloadStarted) return
  reloadStarted = true
  window.location.reload()
}

/**
 * Switch to the newest build, then reload. The page is never reloaded on a
 * timer: until the new worker has taken over, a reload only brings the old
 * build back. A stalled update offers another try instead, and still reloads
 * the page if it completes in the meantime.
 */
async function applyUpdate(skipWaiting: SkipWaiting) {
  updatePrompt = 'reloading'
  const { toast } = await import('vue-sonner')
  const progressId = toast.loading('Updating ChatterMate', {
    description: 'The page reloads by itself when the update is ready.',
  })

  const offerRetry = () => {
    toast.dismiss(progressId)
    toast('The update is taking longer than usual', {
      description: 'The page reloads by itself when the update is ready.',
      duration: Number.POSITIVE_INFINITY,
      action: { label: 'Try again', onClick: () => void applyUpdate(skipWaiting) },
    })
  }
  const stalled = window.setTimeout(offerRetry, UPDATE_STALLED_MS)

  try {
    const registration = await navigator.serviceWorker.getRegistration()
    if (registration) await activateNewestWorker(registration, skipWaiting)
    reloadPage()
  } catch (err) {
    console.error('Failed to apply the update:', err)
    offerRetry()
  } finally {
    window.clearTimeout(stalled)
  }
}

/**
 * Offer the new build rather than forcing it: an agent mid-reply should not
 * have the page reloaded under them. vue-sonner is imported lazily so the
 * registration path stays off the startup critical path.
 */
async function promptForUpdate(skipWaiting: SkipWaiting) {
  // Claimed before the lazy import, so calls that land while it loads don't
  // each open their own toast
  if (updatePrompt !== 'none') return
  updatePrompt = 'showing'
  try {
    const { toast } = await import('vue-sonner')
    const id = toast('A new version of ChatterMate is available', {
      description: 'Reload to pick up the latest changes.',
      duration: Number.POSITIVE_INFINITY,
      onDismiss: () => {
        if (updatePrompt === 'showing') updatePrompt = 'none'
      },
      action: {
        label: 'Reload',
        onClick: () => {
          // Do NOT reload here. registerSW's updateSW ignores its reloadPage
          // argument and only posts SKIP_WAITING, without awaiting activation
          // — it resolves within a tick. Reloading on that raced the handshake
          // and always won: the document came back under the OLD worker with
          // the new one still in `waiting`, so the next load re-dispatched
          // `waiting` and the prompt returned.
          void applyUpdate(skipWaiting)
          toast.dismiss(id)
        },
      },
    })
  } catch (err) {
    updatePrompt = 'none'
    console.error('Failed to show update prompt:', err)
  }
}

export function setupPWA() {
  if (!('serviceWorker' in navigator) || isShopifyEmbedded()) return

  // Clients from pre-PWA deployments still hold the Firebase-only worker that
  // Firebase's getToken() self-registered; drop it so only one SW owns scope /.
  navigator.serviceWorker
    .getRegistrations()
    .then((registrations) => {
      registrations.forEach((registration) => {
        const scriptUrl =
          registration.active?.scriptURL ||
          registration.waiting?.scriptURL ||
          registration.installing?.scriptURL ||
          ''
        if (scriptUrl.endsWith('firebase-messaging-sw.js')) {
          registration.unregister()
        }
      })
    })
    .catch(() => {})

  const updateSW = registerSW({
    immediate: true,
    onNeedRefresh() {
      promptForUpdate(updateSW)
    },
    // Called by registerSW's `controlling` listener, armed just before
    // onNeedRefresh: also covers an update applied from another tab
    onNeedReload: reloadPage,
  })
}

/**
 * The single app SW registration — passed to Firebase's getToken() so it never
 * self-registers a second worker. navigator.serviceWorker.ready never settles
 * when no SW gets registered (vite dev, or a failed registration), so race it
 * against a timeout instead of hanging callers forever.
 */
// Generous enough for a cold first install on most devices; past it, a worker
// still installing is waited for (see below).
const SW_READY_TIMEOUT_MS = 8000

export async function getSWRegistration(): Promise<ServiceWorkerRegistration | undefined> {
  if (!('serviceWorker' in navigator) || isShopifyEmbedded()) return undefined
  const ready = await within(navigator.serviceWorker.ready, SW_READY_TIMEOUT_MS)
  if (ready) return ready

  // A slow first install is still a worker on its way: wait it out, so push
  // registers this visit instead of reading as failed. No worker at all (vite
  // dev, a failed registration) is still undefined.
  const pending = await navigator.serviceWorker.getRegistration().catch(() => undefined)
  const worker = pending?.installing ?? pending?.waiting
  if (!pending || !worker) return undefined
  return (await activates(worker)) ? pending : undefined
}
