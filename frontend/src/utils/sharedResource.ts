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

import { shallowRef, type ShallowRef } from 'vue'
import { onSignedOut } from '@/utils/sessionEvents'

/** How long a page may show what an earlier page fetched before asking again. */
export const SHARED_FRESH_MS = 30_000

export interface SharedResource<T> {
  /** The last answer; null until the first one, and again after signing out. */
  data: Readonly<ShallowRef<T | null>>
  /** Take an answer someone else already fetched. */
  set: (value: T) => void
  /** Ask now. Rejects when the request fails, and the last answer stays. */
  refresh: () => Promise<void>
  /** Ask only when the last answer is old, joining a request already on its way. */
  refreshIfStale: () => Promise<void>
}

/**
 * Server data every dashboard page shows (badges, the plan), kept for the
 * session. Each page mounts its own layout, so data held in the layout was
 * fetched again on every page change, and clicking quickly through the menu
 * ran into the server's rate limit. Create it once, at module scope.
 */
export function createSharedResource<T>(load: () => Promise<T>, freshMs = SHARED_FRESH_MS): SharedResource<T> {
  const data = shallowRef<T | null>(null)
  let loadedAt: number | null = null
  let inFlight: Promise<void> | null = null
  // Bumped by whatever makes an answer still on its way out of date
  let generation = 0

  const set = (value: T) => {
    generation += 1
    data.value = value
    loadedAt = Date.now()
  }

  const refresh = () => {
    generation += 1
    const asked = generation
    const request = load()
      .then((value) => {
        if (asked === generation) set(value)
      })
      .finally(() => {
        if (inFlight === request) inFlight = null
      })
    inFlight = request
    return request
  }

  const refreshIfStale = () => {
    if (inFlight) return inFlight
    if (loadedAt !== null && Date.now() - loadedAt < freshMs) return Promise.resolve()
    return refresh()
  }

  // The next person to sign in on this tab must not see this one's numbers
  onSignedOut(() => {
    generation += 1
    data.value = null
    loadedAt = null
    inFlight = null
  })

  return { data, set, refresh, refreshIfStale }
}
