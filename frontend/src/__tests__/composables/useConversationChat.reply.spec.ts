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
import { defineComponent, h, ref } from 'vue'
import { mount } from '@vue/test-utils'
import type { ChatDetail } from '@/types/chat'

const chatService = vi.hoisted(() => ({ sendReply: vi.fn(), closeChat: vi.fn() }))
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
const socket = vi.hoisted(() => ({
  emit: vi.fn(), on: vi.fn(), off: vi.fn(), onReconnect: vi.fn(), offReconnect: vi.fn(),
}))

vi.mock('@/services/chat', () => ({ chatService }))
vi.mock('@/services/socket', () => ({ socketService: socket }))
vi.mock('@/services/user', () => ({ userService: { getUserId: () => 'me', getCurrentUser: () => null } }))
vi.mock('vue-sonner', () => ({ toast }))
vi.mock('@/composables/useOrgInboxRoom', () => ({ useOrgInboxRoom: () => {} }))
vi.mock('@/components/common/FileUpload.vue', () => ({ default: {} }))

import { useConversationChat } from '@/composables/useConversationChat'
import { useConversationFiles } from '@/composables/useConversationFiles'

const heldChat = (): ChatDetail => ({
  session_id: 's-1',
  status: 'open',
  user_id: 'me',
  channel: 'whatsapp',
  messages: [{ id: 1, message: 'Hi', message_type: 'user', created_at: '2020-01-01T00:00:00Z', attributes: {} }],
} as unknown as ChatDetail)

const setup = (chat = heldChat()) => {
  const emit = vi.fn()
  let api!: ReturnType<typeof useConversationChat>
  mount(defineComponent({
    setup: () => { api = useConversationChat(chat, emit); return () => h('div') },
  }))
  return { api, emit }
}

const storedRow = (clientId: string, attributes = {}) => ({
  id: 42, message: 'On it', message_type: 'agent', created_at: '2026-12-17T10:01:00Z',
  session_id: 's-1', client_id: clientId, user_id: 'me', attributes,
})

const lastMessage = (api: ReturnType<typeof useConversationChat>) =>
  api.formattedMessages.value[api.formattedMessages.value.length - 1]

describe('the composer sends a reply over the API, not the socket (#614)', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends it', async () => {
    chatService.sendReply.mockImplementation((_s: string, p: { client_id: string }) =>
      Promise.resolve({ message: storedRow(p.client_id), can_template: false }))
    const { api } = setup()

    expect(await api.sendReply({ text: 'On it' })).toBe(true)

    expect(socket.emit).not.toHaveBeenCalledWith('agent_message', expect.anything())
    expect(lastMessage(api)).toMatchObject({ id: 42, message: 'On it' })
    expect(lastMessage(api).send_state).toBeUndefined()
  })

  it("sends nothing in a chat you can't reply in", async () => {
    const { api } = setup({ ...heldChat(), user_id: 'teammate' } as ChatDetail)

    expect(await api.sendReply({ text: 'On it' })).toBe(false)
    expect(chatService.sendReply).not.toHaveBeenCalled()
    expect(api.formattedMessages.value).toHaveLength(1)
  })

  it("reports a stored reply the channel didn't deliver, and offers a template", async () => {
    const advice = { delivery_status: 'Outside the 24-hour window' }
    chatService.sendReply.mockImplementation((_s: string, p: { client_id: string }) => Promise.resolve({
      message: storedRow(p.client_id, advice), delivery_error: 'Outside the 24-hour window', can_template: true }))
    const { api } = setup()

    expect(await api.sendReply({ text: 'On it' })).toBe(true)

    expect(lastMessage(api).attributes).toEqual(advice)
    expect(api.templateCanReopen.value).toBe(true)
    expect(toast.error).toHaveBeenCalledWith('Message not delivered', expect.objectContaining({
      description: 'Outside the 24-hour window' }))
  })

  it('keeps an unsent reply in view when the thread is refreshed, and Retry sends it', async () => {
    chatService.sendReply.mockRejectedValueOnce(new Error('Network Error'))
    const { api } = setup()
    expect(await api.sendReply({ text: 'On it' })).toBe(false)
    const unsent = lastMessage(api)
    expect(unsent.send_state).toBe('unsent')

    api.replaceChatFromProps(heldChat())
    expect(lastMessage(api)).toMatchObject({ message: 'On it', send_state: 'unsent' })

    chatService.sendReply.mockResolvedValueOnce({ message: storedRow(unsent.client_id as string), can_template: false })
    expect(await api.retryReply(lastMessage(api))).toBe(true)
    expect(chatService.sendReply).toHaveBeenLastCalledWith('s-1', expect.objectContaining({ client_id: unsent.client_id }))
    expect(lastMessage(api)).toMatchObject({ id: 42, send_state: undefined })
  })
})

describe('a reply with files', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends the files with it, shows them meanwhile and empties the composer', async () => {
    const sendReply = vi.fn().mockResolvedValue(true)
    const newMessage = ref('Here you go')
    const files = useConversationFiles(newMessage, ref(true), sendReply)
    const pdf = { content: 'aGk=', filename: 'invoice.pdf', content_type: 'application/pdf', size: 2 }
    files.handleFilesUploaded([pdf])

    expect(await files.handleSendMessageWithAttachments()).toBe(true)

    expect(sendReply).toHaveBeenCalledWith({
      text: 'Here you go',
      files: [pdf],
      previews: [{ id: -1, filename: 'invoice.pdf', file_url: '', content_type: 'application/pdf', file_size: 2 }],
    })
    expect(newMessage.value).toBe('')
    expect(files.uploadedFiles.value).toEqual([])
  })

  it('sends nothing when there is nothing to send', async () => {
    const sendReply = vi.fn()
    const files = useConversationFiles(ref('  '), ref(true), sendReply)

    expect(await files.handleSendMessageWithAttachments()).toBe(false)
    expect(sendReply).not.toHaveBeenCalled()
  })
})
