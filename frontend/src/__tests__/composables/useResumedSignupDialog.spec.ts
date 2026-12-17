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

// The integrations page reopens a Meta dialog for a login that came back while
// it was closed, once it knows its accounts, and never over an open one.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { useResumedSignupDialog } from '@/composables/useResumedSignupDialog'
import { clearPendingSignup, startPendingSignup } from '@/utils/metaSignupHandoff'
import { answerLogin } from '../stubs/metaLoginPopup'

enableAutoUnmount(afterEach)

const page = (dialogOpen = false) => {
  const open = vi.fn()
  let resumed: ReturnType<typeof useResumedSignupDialog> | null = null
  mount(defineComponent({
    setup: () => {
      resumed = useResumedSignupDialog(open, () => dialogOpen)
      return () => h('div')
    },
  }))
  return { open, accountsLoaded: () => resumed!.accountsLoaded() }
}

const started = (accountId: string | null = 'acc1') =>
  startPendingSignup({ channel: 'messenger', redirectUri: 'https://app.test/cb', accountId, variant: null })

describe('reopening a Meta dialog for a login that came back', () => {
  beforeEach(() => clearPendingSignup())

  it('once the page knows its accounts', () => {
    const pending = started()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    const { open, accountsLoaded } = page()
    expect(open).not.toHaveBeenCalled()
    accountsLoaded()
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ channel: 'messenger', accountId: 'acc1' }))
  })

  it('when the result lands later', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    expect(open).not.toHaveBeenCalled()
    answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('never over a dialog already open, which finishes it itself', () => {
    const pending = started()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    const { open, accountsLoaded } = page(true)
    accountsLoaded()
    expect(open).not.toHaveBeenCalled()
  })

  it('not in a tab in the background, which would race the one in front for the code', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    try {
      answerLogin(pending.state, { code: 'CODE', reaches: 'storage' })
      expect(open).not.toHaveBeenCalled()
    } finally {
      visibility.mockRestore()
    }
  })

  it("on the window's message, when the dialog was closed while it was open", () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    // This tab wrote nothing, so only the message comes
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    window.dispatchEvent(new MessageEvent('message', { origin: window.location.origin, data: { source: 'meta-oauth', state: pending.state } }))
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('not for a message from another site', () => {
    const pending = started(null)
    const { open, accountsLoaded } = page()
    accountsLoaded()
    answerLogin(pending.state, { code: 'CODE', reaches: 'nothing' })
    window.dispatchEvent(new MessageEvent('message', { origin: 'https://evil.test', data: { source: 'meta-oauth' } }))
    expect(open).not.toHaveBeenCalled()
  })

  it('not for a login with nothing back yet', () => {
    started()
    const { open, accountsLoaded } = page()
    accountsLoaded()
    document.dispatchEvent(new Event('visibilitychange'))
    expect(open).not.toHaveBeenCalled()
  })
})
