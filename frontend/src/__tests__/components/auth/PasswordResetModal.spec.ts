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

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'

const post = vi.hoisted(() => vi.fn())
vi.mock('@/services/api', () => ({ default: { post } }))

import PasswordResetModal from '@/components/auth/PasswordResetModal.vue'

const EMAIL = 'sasha@example.com'
const STRONG = 'E2e-New-Passw0rd!'
const REQUEST = '/enterprise/signup/forgot-password/request'
const VERIFY = '/enterprise/signup/forgot-password/verify'
let wrapper: VueWrapper

const open = (accountEmail?: string) => {
  wrapper = mount(PasswordResetModal, { props: { accountEmail } })
}
const submit = async () => {
  await wrapper.find('form').trigger('submit')
  for (let i = 0; i < 10; i++) await Promise.resolve()
}
/** Signed in, with the code sent and the form filled in. */
const atPassword = async (password = STRONG, confirm = password) => {
  open(EMAIL)
  await submit()
  await wrapper.find('#reset-code').setValue('482913')
  await wrapper.find('#reset-new-password').setValue(password)
  await wrapper.find('#reset-confirm-password').setValue(confirm)
}
const refuse = (detail: string) => post.mockRejectedValueOnce({ response: { data: { detail } } })
const alertText = () => wrapper.find('[role="alert"]').text()

describe('PasswordResetModal', () => {
  beforeEach(() => {
    post.mockReset().mockResolvedValue({ data: { message: 'Password reset successful' } })
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => {
    wrapper.unmount()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('asks for the address when nobody is signed in', async () => {
    open()
    expect(wrapper.find('button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.find('#reset-email').setValue(EMAIL)
    await submit()
    expect(post).toHaveBeenCalledWith(REQUEST, { email: EMAIL })
    expect(wrapper.find('#reset-code').exists()).toBe(true)
  })

  it('sends the code to the signed-in address without asking for it', async () => {
    open(EMAIL)
    expect(wrapper.find('#reset-email').exists()).toBe(false)
    expect(wrapper.text()).toContain(EMAIL)
    await submit()
    expect(post).toHaveBeenCalledWith(REQUEST, { email: EMAIL })
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('stays on the first step and says why when the code cannot be sent', async () => {
    open(EMAIL)
    refuse('Too many requests')
    await submit()
    expect(alertText()).toBe('Too many requests')
    expect(wrapper.find('#reset-code').exists()).toBe(false)
  })

  it('saves the password once, says so, then closes itself', async () => {
    await atPassword()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await submit()
    expect(post).toHaveBeenLastCalledWith(VERIFY, { email: EMAIL, otp: '482913', new_password: STRONG })
    expect(wrapper.emitted('reset')).toEqual([[EMAIL]])
    expect(wrapper.find('[role="status"]').text()).toBe('Password reset successful')

    await submit()
    expect(post).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('close')).toBeUndefined()
    vi.advanceTimersByTime(2000)
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it.each([
    ['a mismatch', STRONG, 'Other-Passw0rd!', 'Passwords do not match'],
    ['a weak password', 'weak', 'weak', 'at least 8 characters'],
  ])('refuses %s without calling the server', async (_name, password, confirm, message) => {
    await atPassword(password, confirm)
    await submit()
    expect(alertText()).toContain(message)
    expect(post).toHaveBeenCalledTimes(1)
  })

  it('is not closed by a click beside it, which would lose what was typed', async () => {
    await atPassword()
    await wrapper.find('[role="dialog"]').trigger('click')
    expect(wrapper.emitted('close')).toBeUndefined()
    await wrapper.find('[aria-label="Close"]').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('keeps the form after a wrong code, so only the code is typed again', async () => {
    await atPassword()
    refuse('Invalid code. 2 attempts remaining')
    await submit()
    expect(alertText()).toContain('Invalid code')
    expect(wrapper.emitted('reset')).toBeUndefined()
    expect((wrapper.find('#reset-new-password').element as HTMLInputElement).value).toBe(STRONG)
  })
})
