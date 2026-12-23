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

// What to tap in Meta's window, worded for where it opens.
import { describe, it, expect } from 'vitest'
import { finishStep, signupSteps, whatsAppNothingBack, whatsAppSignupWindow } from '@/utils/metaSignupSteps'
import type { SignupVariant } from '@/utils/metaSdk'

describe('signupSteps', () => {
  it('on a phone, says to tap WhatsApp\'s "Continue to feature setup", not Back, and to come back from WhatsApp Manager', () => {
    const steps = signupSteps('whatsapp', 'phone')
    expect(steps).toHaveLength(4)
    expect(steps[1]).toContain('tap Continue')
    expect(steps[2]).toBe('When Facebook says "Your account is connected", tap "Continue to feature setup", not Back.')
    expect(steps[finishStep(steps)]).toBe('Facebook opens WhatsApp Manager: come back to ChatterMate, which finishes the connection by itself.')
  })

  it('in Meta\'s SDK window on a computer, says to close it', () => {
    const steps = signupSteps('whatsapp', 'sdk')
    expect(steps[1]).toContain('click Continue')
    expect(steps[2]).toContain('close its window')
    expect(steps[finishStep(steps)]).toBe('ChatterMate finishes the connection by itself.')
  })

  it('in our own window on a computer, says to click on, never to close it or go back: its code comes back only by going on', () => {
    const steps = signupSteps('whatsapp', 'computer')
    expect(steps[2]).toBe('When Facebook says "Your account is connected", click "Continue to feature setup".')
    expect(steps[2]).not.toMatch(/close|back/i)
    expect(steps[finishStep(steps)]).toContain('come back to ChatterMate')
  })

  it.each([
    ['phone', 'tap'], ['computer', 'click'],
  ] as const)('says how to run it again when our own window sent nothing back, worded for a %s', (where, press) => {
    expect(whatsAppNothingBack(where)).toBe(
      `Facebook didn't send the connection back. Run it again and ${press} "Continue to feature setup" at the end.`)
  })

  it.each([
    [true, true, 'phone'], [true, false, 'phone'], [false, true, 'sdk'], [false, false, 'computer'],
  ] as const)('a WhatsApp signup on touch=%s with the SDK=%s runs in the %s window', (touch, sdk, where) => {
    expect(whatsAppSignupWindow(touch, sdk)).toBe(where)
  })

  it.each(['messenger', 'instagram'] as const)('has %s\'s own wording', (channel) => {
    const steps = signupSteps(channel, 'phone')
    expect(steps).toHaveLength(4)
    expect(steps[2]).toContain('press Back')
    expect(steps[3]).toBe('ChatterMate finishes the connection by itself.')
    expect(steps.join(' ')).not.toContain('WhatsApp')
  })

  it('a variant\'s own steps replace the channel\'s up to Meta\'s last page', () => {
    const variant = { steps: (onPhone: boolean) => ['Own first.', `Own second, ${onPhone ? 'tap' : 'click'} Next.`, 'Own third.'] } as unknown as SignupVariant
    const steps = signupSteps('whatsapp', 'phone', variant)
    expect(steps).toEqual([
      'Own first.', 'Own second, tap Next.', 'Own third.',
      ...signupSteps('whatsapp', 'phone').slice(2),
    ])
    expect(finishStep(steps)).toBe(4)
    // A variant with nothing of its own keeps the channel's
    expect(signupSteps('whatsapp', 'sdk', {} as SignupVariant)).toEqual(signupSteps('whatsapp', 'sdk'))
  })

  it('keeps each step to one sentence', () => {
    for (const channel of ['whatsapp', 'messenger', 'instagram'] as const) {
      for (const step of (['phone', 'sdk', 'computer'] as const).flatMap((where) => signupSteps(channel, where))) {
        expect(step.replace(/"[^"]*"/g, '').match(/[.!?](\s|$)/g)).toHaveLength(1)
      }
    }
  })
})
