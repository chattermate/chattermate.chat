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
 * Where the login page points people with no account yet at signup, on an
 * edition that has signup: after a sign-in that found no account, and up top
 * for a visitor a tagged link brought (?utm_source=, ?ref=), who is more
 * likely new than back. The community edition has no signup, so neither.
 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import type { LocationQuery } from 'vue-router'
import type { EnterpriseModule } from './useEnterpriseFeatures'

// The link tags the signup page counts as where a visitor came from
export const SIGNUP_TAG_PARAMS = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content', 'ref']
// Keeps where this visitor came from for the signup they may get to through
// Google or Microsoft, which drops the link's tags on the way.
const ATTRIBUTION_MODULE = '/src/modules/enterprise/composables/useSignupAttribution.ts'

type ModuleLoader = (path: string) => Promise<Pick<EnterpriseModule, 'captureSignupAttribution'> | null>

export interface LoginSignupOfferOptions {
  /** Whether this edition has a signup page. */
  hasSignup: boolean
  loadModule: ModuleLoader
}

function tagged(query: LocationQuery): boolean {
  return SIGNUP_TAG_PARAMS.some((name) => {
    const value = query[name]
    return Boolean(Array.isArray(value) ? value[0] : value)
  })
}

export function useLoginSignupOffer({ hasSignup, loadModule }: LoginSignupOfferOptions) {
  const router = useRouter()
  const query = () => router.currentRoute.value.query
  // A Shopify install, the old Shopify popup or any framed login has its own way to sign up
  const framed = window.self !== window.top
  const hasOwnSignupFlow = () => framed || query().shopify_flow === '1' || query().embedded === 'true'

  // A sign-in that came back with no account for its address
  const noAccount = ref(false)
  const referred = computed(() => hasSignup && !hasOwnSignupFlow() && tagged(query()))

  /** After an SSO error: true when it is one signup answers, shown instead. */
  const offerAfterSsoError = (code: string | null): boolean => {
    noAccount.value = hasSignup && code === 'no_account'
    return noAccount.value
  }

  /** Another attempt is under way: the offer no longer applies. */
  const dismiss = () => {
    noAccount.value = false
  }

  // Only a tagged visit: an untagged one (often someone signing back in) says
  // nothing worth keeping, and would only crowd out a later tagged one.
  if (referred.value) {
    loadModule(ATTRIBUTION_MODULE)
      .then((mod) => mod?.captureSignupAttribution?.(query()))
      .catch(() => {
        // Attribution is a nicety; the login page works without it
      })
  }

  return { noAccount, referred, offerAfterSsoError, dismiss }
}
