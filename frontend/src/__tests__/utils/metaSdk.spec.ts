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

import { describe, it, expect } from 'vitest'
import {
  businessLoginUrl,
  instagramLoginUrl,
  parseSignupMessage,
  readSignupMessage,
  signupLoginOptions,
  whatsAppSignupUrl,
  FACEBOOK_DIALOG_BASE,
} from '../../utils/metaSdk'

const message = (data: unknown, origin = 'https://www.facebook.com') =>
  ({ origin, data: typeof data === 'string' ? data : JSON.stringify(data) }) as MessageEvent

const FINISH = {
  type: 'WA_EMBEDDED_SIGNUP',
  event: 'FINISH',
  data: { waba_id: 'WABA9', phone_number_id: 'PN555' },
}

describe('parseSignupMessage', () => {
  it('reads the WABA and phone number from a finished signup', () => {
    expect(parseSignupMessage(message(FINISH))).toEqual({
      waba_id: 'WABA9',
      phone_number_id: 'PN555',
    })
  })

  it('accepts the other Facebook origins the flow can post from', () => {
    for (const origin of ['https://web.facebook.com', 'https://business.facebook.com']) {
      expect(parseSignupMessage(message(FINISH, origin))).not.toBeNull()
    }
  })

  it('rejects a lookalike origin', () => {
    // Meta's own sample uses origin.endsWith('facebook.com'), which these pass.
    for (const origin of ['https://evil-facebook.com', 'https://facebook.com.attacker.io']) {
      expect(parseSignupMessage(message(FINISH, origin))).toBeNull()
    }
  })

  it('rejects a plain http facebook origin', () => {
    expect(parseSignupMessage(message(FINISH, 'http://www.facebook.com'))).toBeNull()
  })

  it('ignores unrelated messages on a trusted origin', () => {
    expect(parseSignupMessage(message({ type: 'SOMETHING_ELSE' }))).toBeNull()
    expect(parseSignupMessage(message('not json at all'))).toBeNull()
  })

  it('ignores a signup that was abandoned rather than finished', () => {
    expect(parseSignupMessage(message({ ...FINISH, event: 'CANCEL' }))).toBeNull()
  })

  it('ignores a finish missing either id', () => {
    expect(parseSignupMessage(message({ ...FINISH, data: { waba_id: 'WABA9' } }))).toBeNull()
    expect(parseSignupMessage(message({ ...FINISH, data: {} }))).toBeNull()
  })
})

describe('readSignupMessage', () => {
  it('reads how a signup went, whatever it is', () => {
    expect(readSignupMessage(message({ type: 'WA_EMBEDDED_SIGNUP', event: 'CANCEL', data: { current_step: 'X' } })))
      .toEqual({ event: 'CANCEL', data: { current_step: 'X' } })
    expect(readSignupMessage(message({ type: 'WA_EMBEDDED_SIGNUP', event: 'ERROR' }))).toEqual({ event: 'ERROR', data: {} })
  })

  it('never reads a page that is not Meta, or a message that is not about signup', () => {
    expect(readSignupMessage(message(FINISH, 'https://evil-facebook.com'))).toBeNull()
    for (const data of [null, 'x', { type: 'OTHER', event: 'ERROR' }, { type: 'WA_EMBEDDED_SIGNUP', event: 5 }]) {
      expect(readSignupMessage(message(data))).toBeNull()
    }
  })
})

describe('signupLoginOptions', () => {
  it('takes what a signup variant also asks for', () => {
    expect(signupLoginOptions('CFG1', 'whatsapp', { featureType: 'x' }).extras).toEqual({ setup: {}, featureType: 'x' })
    expect(signupLoginOptions('CFG1', 'messenger', { featureType: 'x' })).not.toHaveProperty('extras')
  })

  it('asks for a code rather than the default token response', () => {
    expect(signupLoginOptions('CFG1')).toEqual({
      config_id: 'CFG1',
      response_type: 'code',
      override_default_response_type: true,
      extras: { setup: {} },
    })
  })

  it('sends the WhatsApp setup extra for WhatsApp', () => {
    expect(signupLoginOptions('CFG1', 'whatsapp').extras).toEqual({ setup: {} })
  })

  it('omits the setup extra for Facebook Login for Business', () => {
    // extras.setup opens Embedded Signup; Messenger/Instagram must not send it.
    expect(signupLoginOptions('CFG1', 'messenger')).not.toHaveProperty('extras')
    expect(signupLoginOptions('CFG1', 'instagram')).not.toHaveProperty('extras')
  })
})

describe('OAuth login popups', () => {
  const POPUP = { appId: 'FBAPP', graphVersion: 'v21.0', dialogBase: FACEBOOK_DIALOG_BASE, redirectUri: 'https://app.test/cb.html' }

  it('sends Instagram to its own authorize endpoint, not a Facebook dialog', () => {
    const url = new URL(instagramLoginUrl({ appId: 'IGAPP', redirectUri: 'https://app.test/cb.html' }, 'STATE'))

    expect(url.origin + url.pathname).toBe('https://www.instagram.com/oauth/authorize')
    expect(url.searchParams.get('client_id')).toBe('IGAPP')
    expect(url.searchParams.get('response_type')).toBe('code')
    expect(url.searchParams.get('redirect_uri')).toBe('https://app.test/cb.html')
    expect(url.searchParams.get('force_reauth')).toBe('true')
    expect(url.searchParams.get('scope')).toContain('instagram_business_manage_messages')
    // Least privilege: we only read the account and handle DMs, so no
    // comments/publishing/insights scopes to enlarge App Review.
    expect(url.searchParams.get('scope')).not.toContain('content_publish')
    expect(url.searchParams.get('state')).toBe('STATE')
  })

  it('sends Messenger to the Facebook dialog with its configuration', () => {
    const url = new URL(businessLoginUrl({ ...POPUP, configId: 'CFG1' }, 'STATE'))

    expect(url.origin + url.pathname).toBe('https://www.facebook.com/v21.0/dialog/oauth')
    expect(url.searchParams.get('config_id')).toBe('CFG1')
    expect(url.searchParams.get('client_id')).toBe('FBAPP')
    expect(url.searchParams.get('redirect_uri')).toBe('https://app.test/cb.html')
    expect(url.searchParams.get('state')).toBe('STATE')
    expect(url.searchParams.has('extras')).toBe(false)
  })

  it("sends WhatsApp's signup to the same dialog, with the SDK's extras", () => {
    const url = new URL(whatsAppSignupUrl({ ...POPUP, configId: 'WACFG', extras: { featureType: 'x' } }, 'STATE'))

    expect(url.origin + url.pathname).toBe('https://www.facebook.com/v21.0/dialog/oauth')
    expect(url.searchParams.get('config_id')).toBe('WACFG')
    expect(url.searchParams.get('response_type')).toBe('code')
    expect(url.searchParams.get('override_default_response_type')).toBe('true')
    expect(JSON.parse(url.searchParams.get('extras')!)).toEqual({ setup: {}, featureType: 'x' })
  })

  it('opens the dialog where the server says', () => {
    const url = new URL(businessLoginUrl({ ...POPUP, dialogBase: 'http://127.0.0.1:14020/facebook', configId: 'C' }, 'S'))
    expect(url.href.startsWith('http://127.0.0.1:14020/facebook/v21.0/dialog/oauth?')).toBe(true)
  })
})
