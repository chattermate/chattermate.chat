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
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import type { ChatDetail } from '@/types/chat'

const chatService = vi.hoisted(() => ({ closeChat: vi.fn() }))
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
const socket = vi.hoisted(() => ({
  emit: vi.fn(), on: vi.fn(), off: vi.fn(), onReconnect: vi.fn(), offReconnect: vi.fn(),
}))

vi.mock('@/services/chat', () => ({ chatService }))
vi.mock('@/services/socket', () => ({ socketService: socket }))
vi.mock('@/services/user', () => ({ userService: { getUserId: () => 'me', getCurrentUser: () => null } }))
vi.mock('vue-sonner', () => ({ toast }))
vi.mock('@/composables/useOrgInboxRoom', () => ({ useOrgInboxRoom: () => {} }))

import { useConversationChat } from '@/composables/useConversationChat'

const heldChat = (): ChatDetail => ({
  session_id: 's-1',
  status: 'open',
  user_id: 'me',
  channel: 'web',
  messages: [{ id: 1, message: 'Hi', message_type: 'user', created_at: '2026-12-17T10:00:00Z', attributes: {} }],
} as unknown as ChatDetail)

const closedChat = (requestRating = true): ChatDetail => ({
  ...heldChat(),
  status: 'closed',
  messages: [
    ...heldChat().messages,
    { id: 2, message: 'Thank you for contacting us.', message_type: 'system', created_at: '2026-12-17T10:01:00Z',
      attributes: { end_chat: true, request_rating: requestRating } },
  ],
} as unknown as ChatDetail)

const setup = () => {
  const emit = vi.fn()
  let api!: ReturnType<typeof useConversationChat>
  mount(defineComponent({
    setup: () => { api = useConversationChat(heldChat(), emit); return () => h('div') },
  }))
  return { api, emit }
}

describe('closing a chat from the inbox (#614)', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows it closed only from the saved state', async () => {
    let answer!: (chat: ChatDetail) => void
    chatService.closeChat.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const { api, emit } = setup()

    const closing = api.endChat()
    // Waiting on the server: still open, nothing reported
    expect(api.isChatClosed.value).toBe(false)
    expect(toast.success).not.toHaveBeenCalled()

    answer(closedChat())
    expect(await closing).toBe(true)
    expect(chatService.closeChat).toHaveBeenCalledWith('s-1', true)
    expect(api.isChatClosed.value).toBe(true)
    expect(emit).toHaveBeenCalledWith('chatUpdated', closedChat())
    expect(toast.success).toHaveBeenCalledWith('Chat closed',
      expect.objectContaining({ description: 'Customer will be asked for feedback' }))
  })

  it('says nothing of feedback when the server asked for none', async () => {
    chatService.closeChat.mockResolvedValue(closedChat(false))
    const { api } = setup()

    await api.endChat()
    expect(toast.success).toHaveBeenCalledWith('Chat closed', expect.objectContaining({ description: undefined }))
  })

  it('never closes over the socket', async () => {
    chatService.closeChat.mockResolvedValue(closedChat())
    const { api } = setup()

    await api.endChat()
    expect(socket.emit).not.toHaveBeenCalled()
  })

  it('keeps it open, says why and reloads the saved state when the close fails', async () => {
    chatService.closeChat.mockRejectedValue({ response: { data: { detail: 'Only the person handling this chat can close it' } } })
    const { api, emit } = setup()

    expect(await api.endChat()).toBe(false)
    expect(api.isChatClosed.value).toBe(false)
    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalledWith('The chat is still open',
      expect.objectContaining({ description: 'Only the person handling this chat can close it' }))
    expect(emit).toHaveBeenCalledWith('refresh')
    expect(emit).not.toHaveBeenCalledWith('chatUpdated', expect.anything())
  })

  it('tells the agent to try again when there was no answer (offline or timed out)', async () => {
    chatService.closeChat.mockRejectedValue(new Error('timeout of 15000ms exceeded'))
    const { api } = setup()

    expect(await api.endChat()).toBe(false)
    expect(toast.error).toHaveBeenCalledWith('The chat is still open',
      expect.objectContaining({ description: expect.stringContaining('try again') }))
  })

  it('sends one close for a double click', async () => {
    chatService.closeChat.mockResolvedValue(closedChat())
    const { api } = setup()

    const [first, second] = await Promise.all([api.endChat(), api.endChat()])
    expect([first, second]).toEqual([true, false])
    expect(chatService.closeChat).toHaveBeenCalledOnce()
  })

  it('can close again after a failed try', async () => {
    chatService.closeChat.mockRejectedValueOnce(new Error('Network Error')).mockResolvedValueOnce(closedChat())
    const { api } = setup()

    expect(await api.endChat()).toBe(false)
    expect(await api.endChat()).toBe(true)
    expect(api.isChatClosed.value).toBe(true)
  })

  it('leaves the chat the agent moved on to alone when a slow close answers', async () => {
    let answer!: (chat: ChatDetail) => void
    chatService.closeChat.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const { api, emit } = setup()

    const closing = api.endChat()
    api.replaceChatFromProps({ ...heldChat(), session_id: 's-2' } as ChatDetail)
    answer(closedChat())

    expect(await closing).toBe(true)
    expect(api.isChatClosed.value).toBe(false)
    expect(emit).toHaveBeenCalledWith('chatUpdated', closedChat())
  })

  it('says nothing of feedback for a chat that was already closed', async () => {
    const before = closedChat()
    chatService.closeChat.mockResolvedValue(before)
    const emit = vi.fn()
    let api!: ReturnType<typeof useConversationChat>
    mount(defineComponent({
      setup: () => { api = useConversationChat({ ...before, status: 'open' } as ChatDetail, emit); return () => h('div') },
    }))

    await api.endChat()
    expect(toast.success).toHaveBeenCalledWith('Chat closed', expect.objectContaining({ description: undefined }))
  })
})
