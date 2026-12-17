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

import type { ChannelAccount } from '@/services/channels'

const SDK_SRC = 'https://connect.facebook.net/en_US/sdk.js'
const SDK_SCRIPT_ID = 'facebook-jssdk'

/** Where Facebook's OAuth dialog lives, unless the server names another
 * (the e2e suite's fake). Instagram Login is a different provider, not a
 * Facebook dialog, so it has its own endpoint. */
export const FACEBOOK_DIALOG_BASE = 'https://www.facebook.com'
const INSTAGRAM_AUTHORIZE_URL = 'https://www.instagram.com/oauth/authorize'

/**
 * Static page Meta redirects the Login-for-Business popup to (see
 * public/meta-oauth-callback.html). Its full URL — origin + this path — is the
 * redirect_uri, so it must be registered as a Valid OAuth Redirect URI and is
 * sent to the server to exchange the code against.
 */
export const META_OAUTH_CALLBACK_PATH = '/meta-oauth-callback.html'

/**
 * Origins Embedded Signup posts its result from.
 *
 * Meta's own sample checks `origin.endsWith('facebook.com')`, which any
 * attacker can satisfy by registering evil-facebook.com. The signup result
 * names the WhatsApp number we then connect, so this is an exact allowlist.
 */
const TRUSTED_ORIGINS = [
  'https://www.facebook.com',
  'https://web.facebook.com',
  'https://business.facebook.com',
]

/** Channels connectable through a Meta login popup. */
export type SignupChannel = 'whatsapp' | 'messenger' | 'instagram'

export interface SignupSession {
  waba_id: string
  phone_number_id: string
}

interface FacebookSdk {
  init(options: Record<string, unknown>): void
  login(
    callback: (response: { authResponse?: { code?: string } }) => void,
    options: Record<string, unknown>,
  ): void
}

declare global {
  interface Window {
    FB?: FacebookSdk
    fbAsyncInit?: () => void
  }
}

let sdkPromise: Promise<FacebookSdk> | null = null

/** Load and initialise Meta's JS SDK once per page, for a given app. */
export const loadMetaSdk = (appId: string, graphVersion: string): Promise<FacebookSdk> => {
  if (sdkPromise) return sdkPromise

  sdkPromise = new Promise<FacebookSdk>((resolve, reject) => {
    if (window.FB) {
      resolve(window.FB)
      return
    }

    window.fbAsyncInit = () => {
      window.FB?.init({
        appId,
        autoLogAppEvents: true,
        xfbml: false,
        version: graphVersion,
      })
      if (window.FB) resolve(window.FB)
      else reject(new Error('Meta SDK loaded without initialising'))
    }

    if (document.getElementById(SDK_SCRIPT_ID)) return

    const script = document.createElement('script')
    script.id = SDK_SCRIPT_ID
    script.src = SDK_SRC
    script.async = true
    script.defer = true
    script.crossOrigin = 'anonymous'
    script.onerror = () => {
      // Let a later attempt retry rather than caching the failure forever —
      // and take the dead tag with it. Left in place, the retry's `already
      // present?` check above would find it and return from inside the promise
      // executor without resolving or rejecting, so `await loadMetaSdk()` would
      // hang forever: the Embedded Signup button simply never appears, and no
      // catch ever runs to say why.
      script.remove()
      sdkPromise = null
      reject(new Error('Could not load the Meta SDK'))
    }
    document.body.appendChild(script)
  })

  return sdkPromise
}

/**
 * Read a signup result out of a postMessage, or null if it isn't one.
 *
 * WhatsApp Embedded Signup only: it reports the created WABA and phone number
 * through postMessage while the authorization code comes back via the FB.login
 * callback, so the two halves must be correlated by the caller. Facebook Login
 * for Business (Messenger/Instagram) has no postMessage — its code alone is
 * enough — so this is not part of that flow.
 */
export const parseSignupMessage = (event: MessageEvent): SignupSession | null => {
  const message = readSignupMessage(event)
  if (message?.event !== 'FINISH') return null
  const { waba_id: wabaId, phone_number_id: phoneNumberId } = message.data
  if (!wabaId || !phoneNumberId) return null
  return { waba_id: String(wabaId), phone_number_id: String(phoneNumberId) }
}

/** What Embedded Signup says about itself: how it went, and Meta's details. */
export interface SignupMessage {
  event: string
  data: Record<string, unknown>
}

/** Any of Embedded Signup's messages (FINISH, CANCEL, ERROR...), or null if it isn't one. */
export const readSignupMessage = (event: MessageEvent): SignupMessage | null => {
  if (!TRUSTED_ORIGINS.includes(event.origin)) return null
  if (typeof event.data !== 'string') return null
  try {
    const payload = JSON.parse(event.data)
    if (payload?.type !== 'WA_EMBEDDED_SIGNUP' || typeof payload.event !== 'string') return null
    return { event: payload.event, data: payload.data && typeof payload.data === 'object' ? payload.data : {} }
  } catch {
    // Facebook posts unrelated non-JSON messages on these origins too.
    return null
  }
}

/** What Meta's window told us about a WhatsApp signup, for the server to finish it with. */
export interface ServerSignupSession {
  waba_id: string
  phone_number_id?: string
  /** Set up the ordinary way, when an extension's other way was offered */
  ordinary?: boolean
}

/** The account and number a finished signup set up, from Meta's message, or null. */
export const serverSessionFrom = (event: MessageEvent): ServerSignupSession | null => {
  const message = readSignupMessage(event)
  if (!message?.event.startsWith('FINISH') || !message.data.waba_id) return null
  const { waba_id: wabaId, phone_number_id: phoneNumberId } = message.data
  return {
    waba_id: String(wabaId),
    ...(phoneNumberId ? { phone_number_id: String(phoneNumberId) } : {}),
    ...(message.event === 'FINISH' ? { ordinary: true } : {}),
  }
}

/** How a signup went, as a SignupVariant reads it from Meta's messages. */
export type SignupOutcome = { session: unknown } | { error: string }

/**
 * Another way through WhatsApp's Embedded Signup, from an extension: what else
 * to ask Meta's popup for, how its result reads, and how it is connected.
 */
export interface SignupVariant {
  /** The server's name for it, which finishes a signup in our own popup its way */
  name: string
  /** Beside the popup's usual `extras` */
  extras: Record<string, unknown>
  /** How the signup went, or null when this message doesn't say */
  read: (message: SignupMessage) => SignupOutcome | null
  /** `session` is null when Meta's message never arrived (often on phones):
   *  the server then reads the number from the signup. `redirectUri` is the
   *  callback a signup in our own popup was bound to. */
  connect: (code: string, session: unknown | null, redirectUri?: string) => Promise<ChannelAccount>
  /** What was chosen for it, kept so a reloaded page can finish the signup */
  saved: () => Record<string, unknown>
  /** Its own steps in Meta's window up to Meta's last page, when they differ
   *  from the channel's (utils/metaSignupSteps); `press` is tap or click */
  steps?: (press: SignupPress) => string[]
}

/** How the person presses a button: tapping on a phone, clicking on a computer. */
export type SignupPress = 'tap' | 'click'

/** Embedded Signup's `extras`, with a SignupVariant's beside its own `setup`. */
const whatsAppExtras = (extras: Record<string, unknown> = {}) => ({ setup: {}, ...extras })

/**
 * Options for the Meta login popup that onboards a channel.
 *
 * `extras.setup` is WhatsApp Embedded Signup's own parameter — Facebook Login
 * for Business is a plain permissions grant and takes none, so passing it would
 * open the wrong flow.
 */
export const signupLoginOptions = (
  configId: string,
  channel: SignupChannel = 'whatsapp',
  extras: Record<string, unknown> = {},
) => ({
  config_id: configId,
  response_type: 'code',
  override_default_response_type: true,
  ...(channel === 'whatsapp' ? { extras: whatsAppExtras(extras) } : {}),
})

/** What every Meta login popup needs. */
export interface LoginPopupConfig {
  appId: string
  graphVersion: string
  /** FACEBOOK_DIALOG_BASE, unless the server names another */
  dialogBase: string
  /** window.location.origin + META_OAUTH_CALLBACK_PATH */
  redirectUri: string
}

export interface BusinessLoginConfig extends LoginPopupConfig {
  configId: string
}

export interface WhatsAppSignupConfig extends BusinessLoginConfig {
  /** Beside `setup`, as for FB.login (a SignupVariant's) */
  extras?: Record<string, unknown>
}

/** What Instagram Login must grant us: read the account, and handle its DMs. */
const INSTAGRAM_SCOPES = 'instagram_business_basic,instagram_business_manage_messages'

/**
 * Open a login in a popup. It comes back on our own callback page, which
 * hands the code over through metaSignupHandoff; the caller listens there.
 * Null when the browser blocked the popup.
 *
 * Why we drive the dialog ourselves rather than use FB.login: the JS SDK binds
 * the code to an internal xd_arbiter redirect that regenerates every login, so
 * it can never be a registered Valid OAuth Redirect URI — fatal once the app
 * enforces Strict Mode (which it does, non-negotiably). Owning the callback URL
 * means the code is bound to a value the server can reproduce at exchange time.
 * Must run synchronously in the click handler, or the browser blocks it.
 */
export const openLoginPopup = (url: string): Window | null =>
  window.open(url, 'meta-login', 'width=600,height=720')

const facebookDialogUrl = (config: LoginPopupConfig, params: Record<string, string>) =>
  `${config.dialogBase}/${config.graphVersion}/dialog/oauth?` +
  new URLSearchParams({
    client_id: config.appId,
    response_type: 'code',
    override_default_response_type: 'true',
    redirect_uri: config.redirectUri,
    display: 'popup',
    ...params,
  }).toString()

/**
 * Facebook Login for Business — used by Messenger, which connects a Page.
 *
 * The same redirectUri must go to the token exchange, so the caller passes it
 * on to the server.
 */
export const businessLoginUrl = (config: BusinessLoginConfig, state: string): string =>
  facebookDialogUrl(config, { config_id: config.configId, state })

/**
 * WhatsApp's Embedded Signup without the JS SDK, for phones: the SDK hands its
 * code only to the page that opened it, which a phone often reloads or loses
 * on the way. The same configuration and extras as FB.login, but the code
 * comes back on our callback page, which writes it down for the dashboard.
 */
export const whatsAppSignupUrl = (config: WhatsAppSignupConfig, state: string): string =>
  facebookDialogUrl(config, {
    config_id: config.configId,
    state,
    extras: JSON.stringify(whatsAppExtras(config.extras)),
  })

/**
 * Instagram Business Login — a different provider entirely, not a Facebook
 * dialog: the business signs in with Instagram, so no Facebook Page is involved
 * and the resulting token is an Instagram user token.
 */
export const instagramLoginUrl = (config: Pick<LoginPopupConfig, 'appId' | 'redirectUri'>, state: string): string =>
  `${INSTAGRAM_AUTHORIZE_URL}?` +
  new URLSearchParams({
    client_id: config.appId,
    redirect_uri: config.redirectUri,
    response_type: 'code',
    scope: INSTAGRAM_SCOPES,
    state,
    // Make the business pick the account deliberately rather than silently
    // reusing whoever is already signed in on this browser.
    force_reauth: 'true',
  }).toString()
