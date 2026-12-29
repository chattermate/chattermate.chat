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

import { activates, installs, pause, within } from './workerState'

/** One small request for sw.js; a slow or failed check must not hold the update up. */
const UPDATE_CHECK_TIMEOUT_MS = 5000

/**
 * How long to wait for a newer worker to download its precache, one file after
 * another. Generous, since the dashboard stays usable meanwhile. Past it, the
 * build that is already installed is used and the newer one is offered later.
 */
const UPDATE_INSTALL_TIMEOUT_MS = 45000

/** How long the browser gets to move a newer worker into the `waiting` slot. */
const REPLACEMENT_SETTLE_MS = 1000

/**
 * A tab that skipped a release holds one build in `waiting` while a newer one
 * is on the server, or half installed. Taking the waiting one would load the
 * in-between build and prompt again seconds later, so let the newer one in
 * first: once installed, it replaces the waiting worker.
 */
async function fetchNewestWorker(registration: ServiceWorkerRegistration) {
  if (!registration.installing) {
    // Offline, or the check failed: what is already installed still applies
    await within(registration.update().catch(() => undefined), UPDATE_CHECK_TIMEOUT_MS)
  }
  if (registration.installing) {
    await within(installs(registration.installing), UPDATE_INSTALL_TIMEOUT_MS)
  }
}

/**
 * The worker that took a thrown-away one's place, if any. Chrome and Safari
 * report the old worker redundant while `waiting` still holds it, so reading
 * the slot at once would return the same dead worker over and over.
 */
async function replacementFor(worker: ServiceWorker, registration: ServiceWorkerRegistration) {
  await pause(REPLACEMENT_SETTLE_MS)
  return registration.waiting === worker ? null : registration.waiting
}

/**
 * Put the newest installed worker in charge. Resolves once it is, however long
 * that takes: the browser keeps a new worker waiting while the old one still
 * has a request to finish, and a reload before then is answered by the old
 * worker, with the old build.
 */
export async function activateNewestWorker(
  registration: ServiceWorkerRegistration,
  skipWaiting: () => Promise<void>,
): Promise<void> {
  await fetchNewestWorker(registration)

  let worker = registration.waiting
  while (worker) {
    void skipWaiting()
    if (await activates(worker)) return
    worker = await replacementFor(worker, registration)
  }
}
