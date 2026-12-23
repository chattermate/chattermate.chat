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
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, ref, nextTick } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('@/services/sso', () => ({ ssoService: { discover: vi.fn() } }))

import { ssoService } from '@/services/sso'
import { domainOf, LOOKUP_DELAY_MS, useCompanySignIn } from '@/composables/useCompanySignIn'

const ACME = { key: 'microsoft', label: 'Acme', connection: 'c1' }

function setUp() {
  const email = ref('')
  let api!: ReturnType<typeof useCompanySignIn>
  const wrapper = mount(defineComponent({
    setup() {
      api = useCompanySignIn({ email, enabled: true })
      return () => null
    },
  }))
  return { email, api, wrapper }
}

describe('domainOf', () => {
  it.each([
    ['ana@Acme.Example', 'acme.example'],
    ['ana@acme.example.', 'acme.example'],
    ['ana@', ''],
    ['ana@acme', ''],
    ['@acme.example', ''],
    ['no address', ''],
    ['ana@acme.ex ample', ''],
  ])('%s -> %s', (email, domain) => {
    expect(domainOf(email)).toBe(domain)
  })
})

describe('useCompanySignIn', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    ;(ssoService.discover as any).mockReset()
    ;(ssoService.discover as any).mockImplementation(async (d: string) => (d === 'acme.example' ? ACME : null))
  })
  afterEach(() => vi.useRealTimers())

  const settle = async () => {
    vi.advanceTimersByTime(LOOKUP_DELAY_MS)
    await flushPromises()
  }

  it('waits for typing to stop and drops answers for older addresses', async () => {
    const { email, api } = setUp()
    email.value = 'ana@acme.example'
    await nextTick()
    expect(ssoService.discover).not.toHaveBeenCalled()
    email.value = 'ana@acme.examplex'
    await nextTick()
    await settle()
    expect((ssoService.discover as any).mock.calls).toEqual([['acme.examplex']])
    expect(api.offer.value).toBeNull()
  })

  it('ignores a slow answer that arrives after the address changed', async () => {
    let answer!: (value: unknown) => void
    ;(ssoService.discover as any).mockImplementationOnce(() => new Promise((resolve) => { answer = resolve }))
    const { email, api } = setUp()
    email.value = 'ana@acme.example'
    await nextTick()
    vi.advanceTimersByTime(LOOKUP_DELAY_MS)
    email.value = 'ana@other.example'
    await nextTick()
    answer(ACME)
    await flushPromises()
    expect(api.offer.value).toBeNull()
  })

  it('offers the sign-in for its domain and lets the password be chosen', async () => {
    const { email, api } = setUp()
    email.value = 'ana@acme.example'
    await nextTick()
    await settle()
    expect(api.offer.value).toEqual(ACME)
    expect(api.leads.value).toBe(true)
    api.usePassword()
    expect(api.leads.value).toBe(false)
  })

  it('clears the timer when the page goes', async () => {
    const { email, wrapper } = setUp()
    email.value = 'ana@acme.example'
    await nextTick()
    wrapper.unmount()
    await settle()
    expect(ssoService.discover).not.toHaveBeenCalled()
  })

  it('asks again after a failed lookup instead of taking it for none', async () => {
    ;(ssoService.discover as any).mockRejectedValueOnce(new Error('offline'))
    const { email, api } = setUp()
    email.value = 'ana@acme.example'
    await nextTick()
    await settle()
    expect(api.offer.value).toBeNull()
    email.value = 'ana@acme.exampl'
    await nextTick()
    email.value = 'ana@acme.example'
    await nextTick()
    await settle()
    expect(api.offer.value).toEqual(ACME)
  })

  it('keeps the remembered sign-in when it could not be checked', async () => {
    localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'acme.example' }))
    ;(ssoService.discover as any).mockRejectedValueOnce(new Error('offline'))
    setUp()
    await flushPromises()
    expect(JSON.parse(localStorage.getItem('company_sign_in')!)).toEqual({ domain: 'acme.example' })
  })

  it('ignores a remembered value that is not a domain', async () => {
    localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'not a domain' }))
    const { api } = setUp()
    await flushPromises()
    expect(ssoService.discover).not.toHaveBeenCalled()
    expect(api.offer.value).toBeNull()
  })
})
