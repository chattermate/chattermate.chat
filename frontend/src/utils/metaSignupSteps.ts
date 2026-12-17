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
 * runs (the dashboard's dialog and the Shopify app). On a phone, and in our
 * own window on a computer, Meta's last WhatsApp page ("Your account is
 * connected") hands the login back only when "Continue to feature setup" is
 * tapped: Meta then opens WhatsApp Manager in a new tab. Back closes the tab
 * (it has no history), and the login never comes back (seen on Android
 * Chrome, 2026-12-17).
 */

import type { SignupChannel, SignupVariant } from '@/utils/metaSdk'

/** The step ChatterMate takes itself, once Meta's window is done: the last one. */
export const finishStep = (steps: string[]): number => steps.length - 1

/** Where Meta's window runs: a phone's tab, Meta's SDK window, or our own window on a computer. */
export type SignupWindow = 'phone' | 'sdk' | 'computer'

/** Meta's button on its last WhatsApp page that hands the login back. */
export const CONTINUE = 'Continue to feature setup'

/** Said when Meta's WhatsApp window closed and its login never came back. */
export const NOTHING_BACK = `Facebook didn't send the connection back. Start again and tap "${CONTINUE}" at the end.`

const LAST: Record<SignupChannel, Record<SignupWindow, string>> = {
  whatsapp: {
    phone: `When Facebook says "Your account is connected", tap "${CONTINUE}", not Back.`,
    // The SDK has the code already; our own window only hands it over by going on
    sdk: 'When Facebook says "Your account is connected", close its window if it stays open.',
    computer: `When Facebook says "Your account is connected", click "${CONTINUE}".`,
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

/** ChatterMate's own step, last. Where Meta's last WhatsApp page leads on to
 *  WhatsApp Manager, it says to come back from there. */
const finishing = (channel: SignupChannel, where: SignupWindow): string =>
  channel === 'whatsapp' && where !== 'sdk'
    ? 'Come back to ChatterMate from WhatsApp Manager, and it finishes the connection by itself.'
    : 'ChatterMate finishes the connection by itself.'

/** Where a WhatsApp signup runs on this device (as useMetaSignup and the Shopify app choose). */
export const whatsAppSignupWindow = (touch: boolean, sdkLoaded: boolean): SignupWindow =>
  touch ? 'phone' : sdkLoaded ? 'sdk' : 'computer'

/** The steps, worded for where Meta's window runs (tap and Back on a phone):
 *  the channel's (or a variant's own) up to Meta's last page, that page, then ChatterMate's. */
export function signupSteps(channel: SignupChannel, where: SignupWindow, variant?: SignupVariant | null): string[] {
  const press = where === 'phone' ? 'tap' : 'click'
  const first: Record<SignupChannel, string[]> = {
    whatsapp: [
      'Sign in to Facebook and choose your business.',
      `Pick or add your WhatsApp number, then ${press} Continue or Next to the end.`,
    ],
    messenger: [
      'Sign in to Facebook.',
      `Choose your Page, then ${press} Continue to the end.`,
    ],
    instagram: [
      'Sign in to Instagram.',
      `Choose your account and allow ChatterMate, then ${press} Continue to the end.`,
    ],
  }
  const before = variant?.steps?.(where === 'phone') ?? first[channel]
  return [...before, LAST[channel][where], finishing(channel, where)]
}
