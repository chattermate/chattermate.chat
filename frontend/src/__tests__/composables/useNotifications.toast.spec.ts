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


import { describe, it, expect, vi, beforeAll, beforeEach } from 'vitest'
import { ref } from 'vue'
import type { MessagePayload } from 'firebase/messaging'

const mocks = vi.hoisted(() => ({
  onPush: null as null | ((payload: MessagePayload) => void),
  route: { path: '/', query: {} as Record<string, string> },
  toast: vi.fn(),
}))

vi.mock('@/services/firebase', () => ({
  requestNotificationPermission: vi.fn().mockResolvedValue(true),
  refreshFCMToken: vi.fn(),
  getMessagingIfSupported: vi.fn().mockResolvedValue({}),
  notificationPermission: ref('granted'),
}))
vi.mock('firebase/messaging', () => ({
  onMessage: (_messaging: unknown, handler: (payload: MessagePayload) => void) => { mocks.onPush = handler },
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ currentRoute: { get value() { return mocks.route } }, push: vi.fn() }),
}))
vi.mock('vue-sonner', () => ({ toast: Object.assign(mocks.toast, { error: vi.fn(), success: vi.fn() }) }))

const chatPush = (sessionId: string) =>
  ({ data: { type: 'chat', title: 'New message', body: 'Ann sent a new message.', session_id: sessionId } }) as unknown as MessagePayload

describe('chat push toasts', () => {
  beforeAll(async () => {
    const { useNotifications, enableNotifications } = await import('@/composables/useNotifications')
    useNotifications()
    await enableNotifications()
  })

  beforeEach(() => {
    mocks.toast.mockClear()
    mocks.route = { path: '/', query: {} }
  })

  it('toasts a new message from a conversation you are not reading', () => {
    mocks.route = { path: '/conversations', query: { session: 'other' } }
    mocks.onPush!(chatPush('s-1'))
    expect(mocks.toast).toHaveBeenCalledWith('New message', expect.objectContaining({ description: 'Ann sent a new message.' }))
  })

  it('stays quiet for the conversation already open on screen', () => {
    mocks.route = { path: '/conversations', query: { session: 's-1' } }
    mocks.onPush!(chatPush('s-1'))
    expect(mocks.toast).not.toHaveBeenCalled()
  })
})
