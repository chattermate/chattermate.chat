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

import { toast } from 'vue-sonner'

import { faqService } from '@/services/faq'
import type { HelpCenterSettings } from '@/types/faq'

/**
 * Click handler for links to the public help center. A public site opens
 * through the link's own href. A private one would send staff to wherever its
 * visitors sign in, so the click instead opens the link the server makes for
 * this staff member. Bind it to both @click and @auxclick, so a
 * middle-click doesn't open the bare link either.
 */
export function openHelpCenter(event: MouseEvent, settings: HelpCenterSettings | null): void {
  if (!settings?.private) return
  if (event.type === 'auxclick' && event.button !== 1) return
  event.preventDefault()
  // Opened now, inside the click, or the browser blocks it as a popup.
  const tab = window.open('', '_blank')
  if (!tab) {
    // Never navigate this tab away: there may be unsaved edits on it.
    toast.error('Your browser blocked the new tab. Allow pop-ups for this site and try again.')
    return
  }
  tab.opener = null
  faqService
    .getOpenLink()
    .then((url) => {
      tab.location.href = url
    })
    .catch((error: Error) => {
      tab.close()
      toast.error(error.message)
    })
}
