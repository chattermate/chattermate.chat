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
 * Company sign-in on the login page: once the address typed is on a domain
 * whose organization signs in with its own directory, the page offers that
 * sign-in instead of the password (which stays one click away, for admins
 * and anyone the directory doesn't cover) and none of the other providers.
 *
 * Only the domain is looked up, a moment after typing stops, once per domain.
 * The last company sign-in used is remembered on this device, so the next
 * visit leads with it; it is looked up again first, so one switched off or
 * removed since is never offered.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { ssoService, type SsoProvider } from '@/services/sso'

// Wait this long after the last keystroke before looking a domain up
export const LOOKUP_DELAY_MS = 350
const REMEMBERED_KEY = 'company_sign_in'
// A host name as DNS allows it, as the backend checks it
const DOMAIN_PATTERN = /^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/

interface Remembered {
  domain: string
}

/** The domain of an address, lower case, or '' when it has none yet. */
export function domainOf(email: string): string {
  const at = email.lastIndexOf('@')
  if (at < 1) return ''
  const domain = email.slice(at + 1).trim().toLowerCase().replace(/\.$/, '')
  return DOMAIN_PATTERN.test(domain) ? domain : ''
}

function readRemembered(): Remembered | null {
  try {
    const saved = JSON.parse(localStorage.getItem(REMEMBERED_KEY) || 'null')
    return saved && typeof saved.domain === 'string' && DOMAIN_PATTERN.test(saved.domain) ? { domain: saved.domain } : null
  } catch {
    return null
  }
}

function writeRemembered(value: Remembered | null): void {
  try {
    if (value) localStorage.setItem(REMEMBERED_KEY, JSON.stringify(value))
    else localStorage.removeItem(REMEMBERED_KEY)
  } catch {
    // Storage blocked: nothing is remembered, the lookup still works
  }
}

export interface CompanySignInOptions {
  /** The address in the login form. */
  email: Ref<string>
  /** False where the browser can't go to a provider (in a frame). */
  enabled: boolean
}

export function useCompanySignIn({ email, enabled }: CompanySignInOptions) {
  // What each domain looked up uses: a sign-in, or null for none
  const found = new Map<string, SsoProvider | null>()
  const typedOffer = ref<SsoProvider | null>(null)
  // The remembered sign-in, once looked up again, until the person types
  const rememberedOffer = ref<SsoProvider | null>(null)
  const rememberedDomain = ref('')
  // "Use password instead", for the domain it was chosen on
  const passwordChosenFor = ref('')
  let timer: ReturnType<typeof setTimeout> | undefined
  let latest = ''

  // The domain's sign-in, or null for none; undefined when the lookup failed
  // (not remembered, so the next keystroke or visit asks again)
  const lookUp = async (domain: string): Promise<SsoProvider | null | undefined> => {
    if (found.has(domain)) return found.get(domain) ?? null
    try {
      const answer = await ssoService.discover(domain)
      found.set(domain, answer)
      return answer
    } catch {
      return undefined
    }
  }

  const typedDomain = computed(() => domainOf(email.value))

  watch(typedDomain, (domain) => {
    clearTimeout(timer)
    latest = domain
    if (!domain) {
      typedOffer.value = null
      return
    }
    if (found.has(domain)) {
      typedOffer.value = found.get(domain) ?? null
      return
    }
    typedOffer.value = null
    timer = setTimeout(async () => {
      const offer = await lookUp(domain)
      // Typing went on meanwhile: this answer is for an older address
      if (latest === domain) typedOffer.value = offer ?? null
    }, LOOKUP_DELAY_MS)
  })

  // Nothing typed: the remembered sign-in, if still there. Anything typed: its own.
  const offer = computed<SsoProvider | null>(() => {
    if (!enabled) return null
    if (!email.value.trim()) return rememberedOffer.value
    return typedOffer.value
  })
  const domain = computed(() => (email.value.trim() ? typedDomain.value : rememberedDomain.value))
  /** The company sign-in leads: no password field, no other buttons. */
  const leads = computed(() => offer.value !== null && passwordChosenFor.value !== domain.value)
  /** It leads from memory, with nothing typed. */
  const fromMemory = computed(() => leads.value && !email.value.trim())
  /** Only the company sign-in lets this domain in (admins keep the password). */
  const required = computed(() => offer.value?.required === true)

  const usePassword = () => {
    passwordChosenFor.value = domain.value
  }

  /** Back from the password to the company sign-in. */
  const useCompany = () => {
    passwordChosenFor.value = ''
  }

  /** Before sending the browser to it: lead with it on the next visit too. */
  const remember = () => {
    if (domain.value) writeRemembered({ domain: domain.value })
  }

  /** "Not you?": forget it on this device. */
  const forget = () => {
    writeRemembered(null)
    rememberedOffer.value = null
    rememberedDomain.value = ''
  }

  onMounted(async () => {
    const saved = enabled ? readRemembered() : null
    if (!saved) return
    const again = await lookUp(saved.domain)
    if (again === undefined) return // Couldn't ask: keep it for next time
    if (again === null) {
      writeRemembered(null)
      return
    }
    rememberedDomain.value = saved.domain
    rememberedOffer.value = again
  })
  onBeforeUnmount(() => clearTimeout(timer))

  return { offer, leads, fromMemory, required, domain, usePassword, useCompany, remember, forget }
}
