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
 * What to tap in Meta's window, for the steps shown while a one-click connect
 * runs (the dashboard's dialog and the Shopify app). Meta's last WhatsApp
 * page ("Your account is connected") sends its window back to ChatterMate
 * only through "Continue to feature setup", which also opens WhatsApp Manager
 * in a tab of its own. Back closes a phone's tab with nothing sent back.
 */

import type { SignupChannel, SignupVariant } from '@/utils/metaSdk'

/** The step ChatterMate takes itself, once Meta's window is done: the last one. */
export const finishStep = (steps: string[]): number => steps.length - 1

/** Where Meta's window runs: a phone's tab, Meta's SDK window, or our own window on a computer. */
export type SignupWindow = 'phone' | 'sdk' | 'computer'

/** The button on Meta's last WhatsApp page that hands our own window's login back. */
export const WHATSAPP_LAST_BUTTON = 'Continue to feature setup'

const press = (where: SignupWindow) => (where === 'phone' ? 'tap' : 'click')

const LAST: Record<SignupChannel, Record<SignupWindow, string>> = {
  whatsapp: {
    phone: `When Facebook says "Your account is connected", tap "${WHATSAPP_LAST_BUTTON}", not Back.`,
    // The SDK has the code already; our own window only hands it over by going on
    sdk: 'When Facebook says "Your account is connected", close its window if it stays open.',
    computer: `When Facebook says "Your account is connected", click "${WHATSAPP_LAST_BUTTON}".`,
  },
  messenger: {
    phone: 'If Facebook stays on its last page, press Back to return to ChatterMate.',
    sdk: "Facebook's window closes by itself when you're done.",
    computer: "Facebook's window closes by itself when you're done.",
  },
  instagram: {
    phone: 'If Instagram stays on its last page, press Back to return to ChatterMate.',
    sdk: "Instagram's window closes by itself when you're done.",
    computer: "Instagram's window closes by itself when you're done.",
  },
}

const FINISHES = 'ChatterMate finishes the connection by itself.'
const FROM_MANAGER = 'Facebook opens WhatsApp Manager: come back to ChatterMate, which finishes the connection by itself.'

/** ChatterMate's own step, after Meta's window: in ours, WhatsApp's last button takes the person to WhatsApp Manager. */
const OURS: Record<SignupChannel, Record<SignupWindow, string>> = {
  whatsapp: {
    phone: FROM_MANAGER,
    sdk: FINISHES,
    computer: FROM_MANAGER,
  },
  messenger: { phone: FINISHES, sdk: FINISHES, computer: FINISHES },
  instagram: { phone: FINISHES, sdk: FINISHES, computer: FINISHES },
}

/** What to say when our own WhatsApp window closed with nothing sent back (Back on its last page, often). */
export const whatsAppNothingBack = (where: SignupWindow): string =>
  `Facebook didn't send the connection back. Run it again and ${press(where)} "${WHATSAPP_LAST_BUTTON}" at the end.`

/** Where a WhatsApp signup runs on this device (as useMetaSignup and the Shopify app choose). */
export const whatsAppSignupWindow = (touch: boolean, sdkLoaded: boolean): SignupWindow =>
  touch ? 'phone' : sdkLoaded ? 'sdk' : 'computer'

/** The steps, worded for where Meta's window runs (tap on a phone):
 *  the channel's (or a variant's own) up to Meta's last page, that page, then ChatterMate's. */
export function signupSteps(channel: SignupChannel, where: SignupWindow, variant?: SignupVariant | null): string[] {
  const tap = press(where)
  const first: Record<SignupChannel, string[]> = {
    whatsapp: [
      'Sign in to Facebook and choose your business.',
      `Pick or add your WhatsApp number, then ${tap} Continue or Next to the end.`,
    ],
    messenger: [
      'Sign in to Facebook.',
      `Choose your Page, then ${tap} Continue to the end.`,
    ],
    instagram: [
      'Sign in to Instagram.',
      `Choose your account and allow ChatterMate, then ${tap} Continue to the end.`,
    ],
  }
  const before = variant?.steps?.(where === 'phone') ?? first[channel]
  return [...before, LAST[channel][where], OURS[channel][where]]
}
