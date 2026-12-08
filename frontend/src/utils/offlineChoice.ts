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

// Set while the agent has switched themselves offline in this browser, so
// coming back to the dashboard doesn't override that choice.
const OFFLINE_CHOICE_KEY = 'cm_offline_by_choice'

const keyFor = (userId: string) => `${OFFLINE_CHOICE_KEY}:${userId}`

export function rememberChoice(userId: string, online: boolean) {
  try {
    if (online) localStorage.removeItem(keyFor(userId))
    else localStorage.setItem(keyFor(userId), '1')
  } catch {
    // Storage blocked: coming back just puts them online again
  }
}

export function choseOffline(userId: string): boolean {
  try {
    return localStorage.getItem(keyFor(userId)) === '1'
  } catch {
    return false
  }
}

/** Signing out ends the choice: they're offline until the next sign-in puts them online. */
export function forgetOfflineChoice(userId: string) {
  rememberChoice(userId, true)
}
