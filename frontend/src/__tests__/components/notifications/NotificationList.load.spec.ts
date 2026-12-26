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
import { flushPromises, mount } from '@vue/test-utils'
import NotificationList from '@/components/notifications/NotificationList.vue'
import { notificationService } from '@/services/notification'

vi.mock('vue-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('@/services/notification', () => ({ notificationService: { getNotifications: vi.fn() } }))

const notice = (id: number, title: string) => ({
  id, title, type: 'CHAT', message: '', is_read: false, created_at: new Date().toISOString(),
})
const mountDrawer = (isOpen: boolean) =>
  mount(NotificationList, { props: { isOpen }, global: { stubs: { PushOffNotice: true } } })

describe('loading the notification drawer', () => {
  beforeEach(() => {
    vi.mocked(notificationService.getNotifications).mockReset().mockResolvedValue([notice(1, 'New chat')])
  })

  it('asks for nothing on a page where it stays closed', async () => {
    mountDrawer(false)
    await flushPromises()
    expect(notificationService.getNotifications).not.toHaveBeenCalled()
  })

  it('loads the list each time it opens', async () => {
    const wrapper = mountDrawer(false)
    await wrapper.setProps({ isOpen: true })
    expect(wrapper.text()).toContain('Loading notifications')
    await flushPromises()
    expect(wrapper.text()).toContain('New chat')

    vi.mocked(notificationService.getNotifications).mockResolvedValue([notice(2, 'New message')])
    await wrapper.setProps({ isOpen: false })
    await wrapper.setProps({ isOpen: true })
    await flushPromises()
    expect(wrapper.text()).toContain('New message')
  })

  it('recovers from a failed load when opened again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.mocked(notificationService.getNotifications).mockRejectedValueOnce(new Error('503'))
    const wrapper = mountDrawer(true)
    await flushPromises()
    expect(wrapper.text()).toContain('Failed to load notifications')

    await wrapper.setProps({ isOpen: false })
    await wrapper.setProps({ isOpen: true })
    await flushPromises()
    expect(wrapper.text()).toContain('New chat')
  })
})
