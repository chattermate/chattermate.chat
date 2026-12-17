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
 * The dashboard's side of a one-click login the server finishes (see
 * composables/useSignupHandoff and backend api/channels/meta_signups).
 */

import type { SignupsOnServer } from '@/composables/useResumedSignupDialog'
import type { SignupWatchServer } from '@/composables/useSignupWatcher'
import type { SignupServer } from '@/composables/useSignupHandoff'
import channelsService, { type LatestMetaSignup, type MetaSignupStatus } from '@/services/channels'
import type { SignupChannel, SignupVariant } from '@/utils/metaSdk'
import type { PendingSignup } from '@/utils/metaSignupHandoff'

// A page the callback page may send someone back to (as the backend checks it)
const BACK_PATH = /^\/[A-Za-z0-9/_-]*$/

/** The person's last login as this page keeps one. Its age is unknown here,
 *  so it is asked about from now: the server stops knowing it once its code
 *  has run out, which ends it here too. */
export const latestAsPending = (found: LatestMetaSignup): PendingSignup => ({
  state: found.state,
  channel: found.channel,
  redirectUri: found.redirect_uri,
  returnTo: '/',
  accountId: found.account_id,
  variant: null,
  onServer: true,
  startedAt: Date.now(),
})

/** `variant`: the extension's way through WhatsApp's signup, when one was chosen. */
export function dashboardSignupServer(
  channel: SignupChannel,
  variant: () => SignupVariant | null = () => null,
): SignupServer<MetaSignupStatus> {
  return {
    register: (pending) => {
      const other = channel === 'whatsapp' ? variant() : null
      return channelsService.startMetaSignup(pending.state, {
        channel,
        redirect_uri: pending.redirectUri,
        account_id: pending.accountId,
        ...(other ? { variant: other.name, params: pending.variant ?? {} } : {}),
        ...(BACK_PATH.test(pending.returnTo) ? { path: pending.returnTo } : {}),
      })
    },
    status: (state) => channelsService.metaSignupStatus(state),
    deliver: (state, result) => channelsService.deliverMetaSignup(state, result),
    tell: (state, session) => channelsService.tellMetaSignup(state, session),
    forget: (state) => channelsService.forgetMetaSignup(state),
    latest: async () => {
      const found = await channelsService.latestMetaSignup()
      return found ? latestAsPending(found) : null
    },
  }
}

/** For the integrations page: news of a login whose dialog is closed (useResumedSignupDialog). */
export const dashboardSignupsOnServer: SignupsOnServer = {
  status: (state) => channelsService.metaSignupStatus(state),
  latest: async () => {
    const found = await channelsService.latestMetaSignup()
    return found ? { pending: latestAsPending(found), status: found.status } : null
  },
}

/** For the app-wide watcher: logins that end while the person is elsewhere (useSignupWatcher). */
export const dashboardSignupWatch: SignupWatchServer = {
  status: (state) => channelsService.metaSignupStatus(state),
  forget: (state) => channelsService.forgetMetaSignup(state),
}
