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
 * Dashboard single sign-on (Google, Microsoft).
 *
 * The flow is a top-level redirect: the login page sends the browser to
 * `/sso/<provider>/start`, the backend takes it through the provider and
 * brings it back to `/login?sso=ok` with the session cookies already set.
 * A redirect carries no response body, so the user object password login
 * returns is fetched afterwards from `/users/me`.
 */
import type { LocationQuery } from 'vue-router'
import api from './api'
import { getApiUrl } from '@/config/api'
import { userService } from './user'
import { forgetAccessToken } from './sessionClock'
import type { User } from '../types/user'

export interface SsoProvider {
  key: string
  label: string
  /** An organization's own sign-in (its company directory), found by e-mail
   * domain: the sign-in starts with it, so it runs against that directory. */
  connection?: string
  /** The organization lets only its own sign-in in (admins keep the
   * password): the page offers nothing else for that domain. */
  required?: boolean
}

export interface SsoConfig {
  providers: SsoProvider[]
  /** False once an operator made SSO the way in: the page leads with SSO and
   * keeps the password form behind a link, for people not linked yet. */
  passwordLogin: boolean
}

/** What the login page says for each `sso_error` the backend redirects with. */
export const SSO_ERROR_MESSAGES: Record<string, string> = {
  no_account: "There's no account for that email. Ask your admin to invite you.",
  email_unverified: 'The provider has not verified that account\'s e-mail address, so it cannot be linked to a team member.',
  account_inactive: 'Your team account is no longer active. Ask an administrator.',
  ambiguous_account: 'More than one team account uses that e-mail address. Ask an administrator to fix it.',
  already_linked: 'Your team account is linked to a different account from this provider. Ask an administrator to unlink it.',
  wrong_domain: 'This workspace only accepts accounts from its own Google domain.',
  sign_in_refused: 'Your organization does not allow this sign-in. Ask an administrator.',
  invalid_state: 'The sign-in took too long or was already used. Please try again.',
  invalid_token: 'The sign-in could not be verified. Please try again.',
  provider_error: 'The sign-in was cancelled or the provider refused it. Please try again.',
}

/** Back from a Microsoft directory admin's approval of our app (the link on
 * the company sign-in card), by the backend's `sso_consent`. */
export const SSO_CONSENT_MESSAGES: Record<string, string> = {
  granted: 'Microsoft access is approved. Your team can now sign in with Microsoft.',
  refused: "Microsoft access wasn't approved. Ask an admin of your Microsoft directory to open the approval link again.",
}

/** The same, where people can sign up: the login page adds a link to signup. */
export const SSO_NO_ACCOUNT_SIGNUP_MESSAGE = "There's no account for that email yet."

export const ssoService = {
  /** Providers the operator configured (empty means no SSO buttons) and
   * whether password sign-in is still offered. */
  async getConfig(): Promise<SsoConfig> {
    try {
      const { data } = await api.get<{ providers?: SsoProvider[]; password_login?: boolean }>('/sso/config')
      const providers = Array.isArray(data?.providers) ? data.providers : []
      // Never hide the form when there is nothing else to sign in with.
      return { providers, passwordLogin: data?.password_login !== false || providers.length === 0 }
    } catch {
      return { providers: [], passwordLogin: true }
    }
  },

  /** The company sign-in people with an address on `domain` use, if their
   * organization set one up. Only the domain is sent, never the address.
   * Rejects when the lookup fails, so a failure isn't taken for "none". */
  async discover(domain: string): Promise<SsoProvider | null> {
    const { data } = await api.post<{
      provider?: { key?: string; label?: string; connection?: string; required?: boolean } | null
    }>('/sso/discover', { domain })
    const found = data?.provider
    if (!found?.key || !found.label || !found.connection) return null
    return { key: found.key, label: found.label, connection: found.connection, required: found.required === true }
  },

  /** Where the browser goes to sign in with `provider`. `loginQuery` is the
   * login page's query; the backend keeps the parameters it knows
   * (?redirect=, the Shopify flows) and returns them with `?sso=ok`.
   * `connection`: a company sign-in's id (see discover). */
  startUrl(provider: string, loginQuery: LocationQuery = {}, connection?: string): string {
    const params = new URLSearchParams()
    for (const [name, value] of Object.entries(loginQuery)) {
      if (name === 'connection') continue
      for (const item of Array.isArray(value) ? value : [value]) {
        if (typeof item === 'string') params.append(name, item)
      }
    }
    if (connection) params.set('connection', connection)
    const query = params.toString()
    return `${getApiUrl().replace(/\/+$/, '')}/sso/${encodeURIComponent(provider)}/start${query ? `?${query}` : ''}`
  },

  /** After the redirect back: pick up the user the cookies now identify. */
  async completeSignIn(): Promise<User> {
    // The redirect set a new token this page could not read the lifetime of;
    // an older deadline would only trigger a needless refresh.
    forgetAccessToken()
    const response = await api.get<User>('/users/me')
    userService.setCurrentUser(response.data)
    return response.data
  },

  errorMessage(code: string | null | undefined): string {
    return (code && SSO_ERROR_MESSAGES[code]) || 'Single sign-on failed. Please try again.'
  },
}
