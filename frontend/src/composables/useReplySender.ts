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

import { reactive, type Ref } from 'vue'
import { toast } from 'vue-sonner'
import type { ChatDetail, Message } from '@/types/chat'
import { chatService, type ReplyFile, type SentReply } from '@/services/chat'
import { newClientId } from '@/utils/messageMatch'

type Attachment = NonNullable<Message['attachments']>[number]

/** What the agent sends */
export interface ReplyDraft {
  text: string
  files?: ReplyFile[]
  /** Shown in the thread until the stored files replace them (blob URLs) */
  previews?: Attachment[]
}

/** A reply the server hasn't stored yet, with what Retry sends again */
interface PendingReply {
  sessionId: string
  message: Message
  text: string
  files: ReplyFile[]
}

const NOT_SENT_HINT = 'Check your connection, then use Retry on the message.'

const byTime = (a: Message, b: Message) => Date.parse(a.created_at) - Date.parse(b.created_at)

function releasePreviews(message: Message): void {
  for (const attachment of message.attachments ?? []) {
    if (attachment.file_url.startsWith('blob:')) URL.revokeObjectURL(attachment.file_url)
  }
}

/** The bubble becomes the stored row: its id, files and delivery state */
function adoptStored(message: Message, stored: Message): void {
  if (stored.attachments?.length) {
    releasePreviews(message)
    message.attachments = stored.attachments
  }
  message.id = stored.id
  message.user_id = stored.user_id ?? message.user_id
  message.attributes = stored.attributes ?? message.attributes
  message.external_message_id = stored.external_message_id ?? message.external_message_id
  message.channel_status = stored.channel_status ?? message.channel_status
  message.send_state = undefined
}

/**
 * Replies from the inbox. A reply shows in the thread at once and counts as
 * sent only once the server has stored it; until then it reads Sending, and
 * if it doesn't get there it stays in the thread, unsent, with Retry. Retry
 * sends the same client_id, so a reply that did arrive is never stored or
 * sent to the customer twice.
 */
export function useReplySender(
  chat: Ref<ChatDetail>,
  currentUserId: string | null,
  /** Stored: the caller reports a reply that didn't reach the customer */
  onStored: (sent: SentReply, sessionId: string) => void,
) {
  const pending = new Map<string, PendingReply>()

  const deliver = async (reply: PendingReply): Promise<boolean> => {
    const { message } = reply
    const clientId = message.client_id as string
    message.send_state = 'sending'
    try {
      const sent = await chatService.sendReply(reply.sessionId, { message: reply.text, client_id: clientId, files: reply.files })
      pending.delete(clientId)
      adoptStored(message, sent.message)
      onStored(sent, reply.sessionId)
      return true
    } catch (err: any) {
      // A refetch already listed it stored: the answer was lost, not the reply
      if (!pending.has(clientId)) {
        message.send_state = undefined
        return true
      }
      message.send_state = 'unsent'
      toast.error('Reply not sent', {
        description: err?.response?.data?.detail || NOT_SENT_HINT,
        duration: 6000,
        closeButton: true,
      })
      return false
    }
  }

  /** Show the reply and send it; true once the server has stored it */
  const send = (draft: ReplyDraft): Promise<boolean> => {
    const sessionId = chat.value.session_id
    const createdAt = new Date().toISOString()
    const message = reactive<Message>({
      message: draft.text,
      message_type: 'agent',
      created_at: createdAt,
      session_id: sessionId,
      client_id: newClientId(),
      user_id: currentUserId,
      attachments: draft.previews?.length ? draft.previews : undefined,
    })
    chat.value.messages.push(message)
    chat.value.updated_at = createdAt
    const reply: PendingReply = { sessionId, message, text: draft.text, files: draft.files ?? [] }
    pending.set(message.client_id as string, reply)
    return deliver(reply)
  }

  /** Send an unsent reply again, as the same reply */
  const retry = (message: Pick<Message, 'client_id'>): Promise<boolean> => {
    const reply = message.client_id ? pending.get(message.client_id) : undefined
    if (!reply || reply.message.send_state !== 'unsent') return Promise.resolve(false)
    return deliver(reply)
  }

  /**
   * A chat's messages as the server listed them, with this tab's replies to it
   * that it hasn't stored yet: a refetch must not make an unsent reply vanish.
   * One the list has as a stored row was stored after all, and needs nothing
   * more. (The list may hold the bubble itself: the chat passed back down.)
   */
  const withUnstored = (next: ChatDetail): Message[] => {
    const stored = new Set(next.messages.filter((m) => m.id != null).map((m) => m.client_id))
    const shown = new Set(next.messages.map((m) => m.client_id))
    const unstored: Message[] = []
    for (const [clientId, reply] of pending) {
      if (reply.sessionId !== next.session_id) continue
      if (stored.has(clientId)) {
        pending.delete(clientId)
      } else if (!shown.has(clientId)) {
        unstored.push(reply.message)
      }
    }
    return unstored.length ? [...next.messages, ...unstored].sort(byTime) : next.messages
  }

  return { send, retry, withUnstored }
}
