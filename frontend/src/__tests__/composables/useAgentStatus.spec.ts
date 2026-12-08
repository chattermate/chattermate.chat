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

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import type { User } from '@/types/user'

const updateUserStatus = vi.fn()
const toastError = vi.fn()

vi.mock('@/services/users', () => ({ updateUserStatus: (...a: unknown[]) => updateUserStatus(...a) }))
vi.mock('@/services/user', () => ({ userService: { setCurrentUser: vi.fn() } }))
vi.mock('vue-sonner', () => ({ toast: { error: (...a: unknown[]) => toastError(...a) } }))

import { resetReturnCheck, useAgentStatus } from '@/composables/useAgentStatus'
import { forgetOfflineChoice } from '@/utils/offlineChoice'

const agent = (isOnline: boolean) => ref({ id: 'u1', is_online: isOnline } as User)

describe('useAgentStatus', () => {
  beforeEach(() => {
    localStorage.clear()
    resetReturnCheck()
    updateUserStatus.mockReset().mockResolvedValue(undefined)
    toastError.mockReset()
  })

  it('puts an offline agent online when they come back to the dashboard', async () => {
    const user = agent(false)
    await useAgentStatus(user).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenCalledWith('u1', true)
    expect(user.value.is_online).toBe(true)
  })

  it('reasserts online even when the stored copy already says online', async () => {
    await useAgentStatus(agent(true)).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenCalledWith('u1', true)
  })

  it('keeps an agent offline who switched themselves offline', async () => {
    const user = agent(true)
    await useAgentStatus(user).setOnline(false)
    resetReturnCheck() // a later page load
    updateUserStatus.mockClear()

    await useAgentStatus(user).comeOnlineOnReturn()
    expect(updateUserStatus).not.toHaveBeenCalled()
    expect(user.value.is_online).toBe(false)
  })

  it('comes back online again once they switch themselves back on', async () => {
    const user = agent(true)
    const status = useAgentStatus(user)
    await status.setOnline(false)
    await status.setOnline(true)
    resetReturnCheck()
    updateUserStatus.mockClear()

    await useAgentStatus(agent(false)).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenCalledWith('u1', true)
  })

  it('forgets the choice at sign-out, so the next visit comes back online', async () => {
    const user = agent(true)
    await useAgentStatus(user).setOnline(false)
    forgetOfflineChoice('u1')
    resetReturnCheck()
    updateUserStatus.mockClear()

    await useAgentStatus(agent(false)).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenCalledWith('u1', true)
  })

  it('checks once per page load, not on every layout mount', async () => {
    await useAgentStatus(agent(false)).comeOnlineOnReturn()
    await useAgentStatus(agent(false)).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenCalledTimes(1)
  })

  it('stays quiet when the automatic change fails, and remembers nothing', async () => {
    updateUserStatus.mockRejectedValueOnce(new Error('down'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const user = agent(false)
    await useAgentStatus(user).comeOnlineOnReturn()
    expect(toastError).not.toHaveBeenCalled()
    expect(user.value.is_online).toBe(false)
  })

  it('does not remember a switch the server refused', async () => {
    updateUserStatus.mockRejectedValueOnce(new Error('down'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const user = agent(true)
    await useAgentStatus(user).setOnline(false)
    expect(toastError).toHaveBeenCalled()
    resetReturnCheck()

    await useAgentStatus(user).comeOnlineOnReturn()
    expect(updateUserStatus).toHaveBeenLastCalledWith('u1', true)
  })
})
