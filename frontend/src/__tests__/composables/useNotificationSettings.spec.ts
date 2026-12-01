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

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useNotificationSettings } from '@/composables/useNotificationSettings'
import { notificationService } from '@/services/notification'

vi.mock('@/services/notification', () => ({
  notificationService: {
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
  },
}))

vi.mock('vue-sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

const defaults = {
  notify_new_chat: false,
  notify_chat_transfer: true,
  notify_chat_assigned: true,
  notify_new_message: true,
}

describe('useNotificationSettings', () => {
  beforeEach(() => {
    vi.mocked(notificationService.getSettings).mockResolvedValue({ ...defaults })
    vi.mocked(notificationService.updateSettings).mockReset()
  })

  it('loads the current preferences', async () => {
    const { settings, isLoading, load } = useNotificationSettings()
    await load()

    expect(isLoading.value).toBe(false)
    expect(settings.value).toEqual(defaults)
  })

  it('applies a toggle optimistically and keeps the server response', async () => {
    vi.mocked(notificationService.updateSettings).mockResolvedValue({
      ...defaults,
      notify_new_chat: true,
    })

    const { settings, load, save } = useNotificationSettings()
    await load()
    await save({ notify_new_chat: true })

    expect(notificationService.updateSettings).toHaveBeenCalledWith({ notify_new_chat: true })
    expect(settings.value?.notify_new_chat).toBe(true)
  })

  it('rolls the toggle back when the save fails', async () => {
    vi.mocked(notificationService.updateSettings).mockRejectedValue(new Error('nope'))

    const { settings, load, save } = useNotificationSettings()
    await load()
    await save({ notify_chat_transfer: false })

    expect(settings.value).toEqual(defaults)
  })
})
