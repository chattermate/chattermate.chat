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
import type { ChatDetail, Message } from '@/types/chat'
import type { SentReply } from '@/services/chat'

const chatService = vi.hoisted(() => ({ sendReply: vi.fn() }))
const toast = vi.hoisted(() => ({ error: vi.fn() }))

vi.mock('@/services/chat', () => ({ chatService }))
vi.mock('vue-sonner', () => ({ toast }))

import { useReplySender } from '@/composables/useReplySender'

const customerSaid: Message = { id: 1, message: 'Hi', message_type: 'user', created_at: '2020-01-01T00:00:00Z', session_id: 's-1' }

const chatOf = (sessionId = 's-1', messages: Message[] = [customerSaid]): ChatDetail =>
  ({ session_id: sessionId, status: 'open', user_id: 'me', messages: [...messages] } as unknown as ChatDetail)

/** The server's answer for a reply it stored as row `id` */
const stored = (id: number, clientId: string, extra: Partial<SentReply> = {}): SentReply => ({
  message: { id, message: 'On it', message_type: 'agent', created_at: '2026-12-17T10:01:00Z',
    session_id: 's-1', client_id: clientId, user_id: 'me', attributes: {} },
  delivery_error: null,
  can_template: false,
  ...extra,
})

/** A request the test answers or fails when it chooses */
function pendingRequest() {
  let resolve!: (sent: SentReply) => void
  let reject!: (err: unknown) => void
  chatService.sendReply.mockReturnValueOnce(new Promise((res, rej) => { resolve = res; reject = rej }))
  return { resolve: (sent: SentReply) => resolve(sent), reject: (err: unknown) => reject(err) }
}

const setup = () => {
  const chat = ref(chatOf())
  const onStored = vi.fn()
  const sender = useReplySender(chat, 'me', onStored)
  const bubble = () => chat.value.messages[chat.value.messages.length - 1]
  return { chat, onStored, sender, bubble }
}

const networkDown = Object.assign(new Error('Network Error'), { code: 'ERR_NETWORK' })

describe('replying from the inbox (#614)', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the reply at once and counts it sent only once the server stored it', async () => {
    const request = pendingRequest()
    const { sender, bubble, onStored } = setup()

    const sending = sender.send({ text: 'On it' })

    expect(bubble()).toMatchObject({ message: 'On it', message_type: 'agent', user_id: 'me', send_state: 'sending' })
    expect(bubble().id).toBeUndefined()
    const clientId = bubble().client_id
    expect(chatService.sendReply).toHaveBeenCalledWith('s-1', { message: 'On it', client_id: clientId, files: [] })

    request.resolve(stored(42, clientId as string))
    expect(await sending).toBe(true)
    expect(bubble().id).toBe(42)
    expect(bubble().send_state).toBeUndefined()
    expect(onStored).toHaveBeenCalledWith(stored(42, clientId as string), 's-1')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('keeps a reply the server never answered in the thread, unsent, and says so', async () => {
    const request = pendingRequest()
    const { sender, bubble, chat, onStored } = setup()

    const sending = sender.send({ text: 'On it' })
    request.reject(networkDown)

    expect(await sending).toBe(false)
    expect(chat.value.messages).toHaveLength(2)
    expect(bubble()).toMatchObject({ message: 'On it', send_state: 'unsent' })
    expect(bubble().id).toBeUndefined()
    expect(onStored).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalledWith('Reply not sent', expect.objectContaining({
      description: expect.stringContaining('Retry') }))
  })

  it("says why when the server refused it", async () => {
    chatService.sendReply.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'This chat is closed. Reopen it to reply.' } } })
    const { sender, bubble } = setup()

    expect(await sender.send({ text: 'On it' })).toBe(false)
    expect(bubble().send_state).toBe('unsent')
    expect(toast.error).toHaveBeenCalledWith('Reply not sent', expect.objectContaining({
      description: 'This chat is closed. Reopen it to reply.' }))
  })

  it('retries as the same reply, so the server can tell it was already stored', async () => {
    chatService.sendReply.mockRejectedValueOnce(networkDown)
    const { sender, bubble, chat } = setup()
    await sender.send({ text: 'On it', files: [{ content: 'aGk=', filename: 'a.txt', content_type: 'text/plain', size: 2 }] })
    const first = chatService.sendReply.mock.calls[0][1]

    const request = pendingRequest()
    const retrying = sender.retry(bubble())
    expect(bubble().send_state).toBe('sending')
    expect(chatService.sendReply).toHaveBeenLastCalledWith('s-1', first)

    // The first attempt had in fact been stored: the server answers with that row
    request.resolve(stored(42, first.client_id))
    expect(await retrying).toBe(true)
    expect(chat.value.messages).toHaveLength(2)
    expect(bubble()).toMatchObject({ id: 42, send_state: undefined })
  })

  it('sends nothing for a Retry while it is still sending, or once stored', async () => {
    const request = pendingRequest()
    const { sender, bubble } = setup()
    const sending = sender.send({ text: 'On it' })

    expect(await sender.retry(bubble())).toBe(false)
    request.resolve(stored(42, bubble().client_id as string))
    await sending
    expect(await sender.retry(bubble())).toBe(false)
    expect(chatService.sendReply).toHaveBeenCalledTimes(1)
  })

  it('gives each reply its own id, so two the same are both sent', async () => {
    chatService.sendReply.mockResolvedValue(stored(1, 'x'))
    const { sender } = setup()

    await sender.send({ text: 'Thanks' })
    await sender.send({ text: 'Thanks' })

    const [a, b] = chatService.sendReply.mock.calls.map((call) => call[1].client_id)
    expect(a).toBeTruthy()
    expect(a).not.toBe(b)
  })

  it('swaps the preview images for the stored files', async () => {
    // jsdom has no object URLs
    const revoke = vi.fn()
    URL.revokeObjectURL = revoke
    const request = pendingRequest()
    const { sender, bubble } = setup()
    const preview = { id: -1, filename: 'a.png', file_url: 'blob:local/1', content_type: 'image/png', file_size: 2 }
    const sending = sender.send({ text: '', previews: [preview] })
    expect(bubble().attachments).toEqual([preview])

    const saved = { ...preview, id: 7, file_url: 'https://files.example/a.png?sig=1' }
    request.resolve(stored(42, bubble().client_id as string, {
      message: { ...stored(42, '').message, client_id: bubble().client_id, attachments: [saved] } }))
    await sending

    expect(bubble().attachments).toEqual([saved])
    expect(revoke).toHaveBeenCalledWith('blob:local/1')
    Reflect.deleteProperty(URL, 'revokeObjectURL')
  })

  describe('when the thread is fetched again', () => {
    const unsentReply = async () => {
      chatService.sendReply.mockRejectedValueOnce(networkDown)
      const ctx = setup()
      await ctx.sender.send({ text: 'On it' })
      return ctx
    }

    it('keeps an unsent reply, in time order', async () => {
      const { sender, bubble } = await unsentReply()
      const local = bubble()
      const later: Message = { id: 2, message: 'Hello?', message_type: 'user', created_at: '2099-01-01T00:00:00Z', session_id: 's-1' }

      const messages = sender.withUnstored(chatOf('s-1', [customerSaid, later]))

      expect(messages).toEqual([customerSaid, local, later])
    })

    it("doesn't add it twice when the chat passed back down already has it", async () => {
      const { sender, chat } = await unsentReply()

      expect(sender.withUnstored(chatOf('s-1', chat.value.messages))).toHaveLength(2)
      // Still unsent, still retryable
      chatService.sendReply.mockResolvedValueOnce(stored(42, chat.value.messages[1].client_id as string))
      expect(await sender.retry(chat.value.messages[1])).toBe(true)
    })

    it('drops it once the server lists it: it was stored after all', async () => {
      const { sender, bubble } = await unsentReply()
      const row = stored(42, bubble().client_id as string).message

      expect(sender.withUnstored(chatOf('s-1', [customerSaid, row]))).toEqual([customerSaid, row])
      // Nothing left to retry
      expect(await sender.retry(bubble())).toBe(false)
      expect(chatService.sendReply).toHaveBeenCalledTimes(1)
    })

    it('takes a reply listed stored while its answer was on the way as sent, without a toast', async () => {
      const request = pendingRequest()
      const { sender, bubble } = setup()
      const sending = sender.send({ text: 'On it' })
      const row = stored(42, bubble().client_id as string).message

      sender.withUnstored(chatOf('s-1', [customerSaid, row]))
      request.reject(networkDown)

      expect(await sending).toBe(true)
      expect(bubble().send_state).toBeUndefined()
      expect(toast.error).not.toHaveBeenCalled()
    })

    it("leaves other conversations' lists alone", async () => {
      const { sender } = await unsentReply()
      const other = chatOf('s-2')

      expect(sender.withUnstored(other)).toBe(other.messages)
    })
  })
})
