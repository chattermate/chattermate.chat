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
 * while its dialog isn't open (a phone reloaded the page while Facebook or
 * WhatsApp was in front), open that dialog again so it can finish. The dialog
 * itself takes the result (useSignupHandoff).
 *
 * Only the tab in front does: another tab on this page must not open a dialog
 * and race the first for a code Meta takes once.
 */

import { onBeforeUnmount, onMounted } from 'vue'
import { SIGNUP_RESULT_KEY, hasSignupResult, pendingSignup, type PendingSignup } from '@/utils/metaSignupHandoff'

export function useResumedSignupDialog(
  open: (pending: PendingSignup) => void,
  /** A Meta dialog is open already, and finishes it itself */
  isOpen: () => boolean,
) {
  // Not before the page knows its accounts: a reconnect reopens on its account
  let loaded = false

  const check = () => {
    if (!loaded || isOpen() || document.visibilityState !== 'visible') return
    const pending = pendingSignup()
    if (pending && hasSignupResult(pending.channel)) open(pending)
  }
  const onStorage = (event: StorageEvent) => {
    if (event.key === SIGNUP_RESULT_KEY && event.newValue) check()
  }
  // This tab wrote nothing, so no storage event: the dialog was closed while
  // its popup was open, and the popup's message is what comes back
  const onMessage = (event: MessageEvent) => {
    if (event.origin === window.location.origin && event.data?.source === 'meta-oauth') check()
  }

  onMounted(() => {
    window.addEventListener('storage', onStorage)
    window.addEventListener('message', onMessage)
    window.addEventListener('focus', check)
    document.addEventListener('visibilitychange', check)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('storage', onStorage)
    window.removeEventListener('message', onMessage)
    window.removeEventListener('focus', check)
    document.removeEventListener('visibilitychange', check)
  })

  /** The page has loaded its accounts: look now, and whenever a result lands. */
  const accountsLoaded = () => {
    loaded = true
    check()
  }

  return { accountsLoaded }
}
