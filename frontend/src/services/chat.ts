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

import api from './api'
import type { Conversation, ChatDetail, ConversationNote, CustomerInfo, InboxCounts, InboxSort, InboxViewKey, Message } from '@/types/chat'
import { isEmbeddedShopify } from '@/utils/shopifyEmbed'
import emitter from '@/utils/emitter'
import type { OutgoingFile } from '@/composables/useStagedFiles'

/**
 * How long a reply or a close may take before the inbox says it didn't go
 * through. Both send to the customer before answering, and a channel send can
 * take 20s (email, then again through the fallback relay).
 */
export const CUSTOMER_SEND_TIMEOUT_MS = 60_000

/** A file sent with a reply */
export type ReplyFile = OutgoingFile

/** A reply from the inbox; the same client_id sent again stores nothing twice */
export interface ReplyPayload {
  message: string
  client_id: string
  files?: ReplyFile[]
}

/** The reply as stored, and whether it reached the customer */
export interface SentReply {
  message: Message
  /** Stored but not delivered: why, and the fix */
  delivery_error?: string | null
  /** A WhatsApp template would reopen the conversation */
  can_template: boolean
}

interface ChatParams {
  skip?: number
  limit?: number
  agent_id?: string
  status?: 'open' | 'closed' | 'transferred' | string
  user_id?: string
  customer_email?: string
  date_from?: string
  date_to?: string
  view?: InboxViewKey
  channel?: string
  /** Customer name, email or phone */
  q?: string
  sort?: InboxSort
  /** Where "today" starts for resolved_by_ai: the viewer's local midnight */
  today_start?: string
}

/** The viewer's local midnight, as the server compares "resolved today" to it. */
export function localDayStart(now = new Date()): string {
  const midnight = new Date(now)
  midnight.setHours(0, 0, 0, 0)
  return midnight.toISOString()
}

let inboxCountsInFlight: Promise<InboxCounts> | null = null
// Bumped by each change: a counts request started before it can't answer for after it
let inboxGeneration = 0
let inFlightGeneration = -1

/** Something changed the views' sizes: tell the inbox and the nav badge. */
export function inboxChanged(): void {
  inboxGeneration += 1
  emitter.emit('inbox-changed')
}

export const chatService = {
  async getRecentChats(params?: ChatParams) {
    const embedded = isEmbeddedShopify()
    
    const endpoint = embedded ? '/chats/recent/shopify' : '/chats/recent'
    const response = await api.get(endpoint, { params })
    return response.data as Conversation[]
  },

  /**
   * Each inbox view's size: the nav badges and the inbox's view list. Callers
   * at the same moment (both refresh on 'inbox-changed') share one request,
   * and every answer is broadcast ('inbox-counts') so the badge can use the
   * inbox's instead of asking again.
   */
  getInboxCounts(): Promise<InboxCounts> {
    if (inboxCountsInFlight && inFlightGeneration === inboxGeneration) return inboxCountsInFlight
    inFlightGeneration = inboxGeneration
    const request: Promise<InboxCounts> = api
      .get<InboxCounts>('/chats/counts', { params: { today_start: localDayStart() } })
      .then((response) => {
        emitter.emit('inbox-counts', response.data)
        return response.data
      })
      .finally(() => { if (inboxCountsInFlight === request) inboxCountsInFlight = null })
    inboxCountsInFlight = request
    return request
  },

  async getChatDetail(sessionId: string) {
    const embedded = isEmbeddedShopify()
    
    const endpoint = embedded ? `/chats/${sessionId}/shopify` : `/chats/${sessionId}`
    const response = await api.get<ChatDetail>(endpoint)
    return response.data
  },

  /** Name the conversation's customer (channels often give only an id). */
  async renameCustomer(sessionId: string, fullName: string): Promise<CustomerInfo> {
    const response = await api.patch<CustomerInfo>(`/chats/${sessionId}/customer`, { full_name: fullName })
    return response.data
  },

  async takeoverChat(sessionId: string): Promise<void> {
    const response = await api.post(`/sessions/${sessionId}/takeover`)
    inboxChanged()
    return response.data
  },

  /** Stop the AI on this chat and queue it for the team, without claiming it. */
  async routeToHuman(sessionId: string): Promise<ChatDetail> {
    const response = await api.post(`/sessions/${sessionId}/route-to-human`)
    inboxChanged()
    return response.data as ChatDetail
  },

  /** Give the chat back to the AI: nobody holds it and it leaves the queue. */
  async releaseToAi(sessionId: string): Promise<ChatDetail> {
    const response = await api.post(`/sessions/${sessionId}/release`)
    inboxChanged()
    return response.data as ChatDetail
  },

  /** Change a reply you sent; the customer's copy changes too. */
  async editMessage(sessionId: string, messageId: number, message: string): Promise<Message> {
    const response = await api.patch(`/sessions/${sessionId}/messages/${messageId}`, { message })
    return response.data as Message
  },

  /**
   * Close a chat you hold; the customer gets the closing message. Answers with
   * the chat as saved, and with it unchanged when it was already closed.
   */
  async closeChat(sessionId: string, requestRating = true): Promise<ChatDetail> {
    const response = await api.post(`/sessions/${sessionId}/close`, { request_rating: requestRating },
      { timeout: CUSTOMER_SEND_TIMEOUT_MS })
    inboxChanged()
    return response.data as ChatDetail
  },

  /**
   * Reply to the customer in a chat you hold. Answers once it's stored; sent
   * again with the same client_id it answers with the reply already stored.
   */
  async sendReply(sessionId: string, payload: ReplyPayload): Promise<SentReply> {
    const response = await api.post(`/sessions/${sessionId}/messages`, payload,
      { timeout: CUSTOMER_SEND_TIMEOUT_MS })
    return response.data as SentReply
  },

  /** Keep a file for your next reply in the chat (one too large to go inside it) */
  async holdReplyFile(sessionId: string, file: File, onProgress: (done: number) => void, signal: AbortSignal): Promise<number> {
    const form = new FormData()
    form.append('file', file)
    const response = await api.post(`/sessions/${sessionId}/files`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      signal,
      onUploadProgress: ({ loaded, total }) => { if (total) onProgress(loaded / total) },
    })
    return response.data.id
  },

  /** Take back a file kept for a reply */
  async dropReplyFile(sessionId: string, uploadId: number): Promise<void> {
    await api.delete(`/sessions/${sessionId}/files/${uploadId}`)
  },

  /** Open a closed chat again, held by you: you reply next. */
  async reopenChat(sessionId: string): Promise<ChatDetail> {
    const response = await api.post(`/sessions/${sessionId}/reopen`)
    inboxChanged()
    return response.data as ChatDetail
  },

  /** A note for the team on this conversation; the teammates in `mentions` are notified. */
  async addNote(sessionId: string, body: string, mentions: string[]): Promise<ConversationNote> {
    const response = await api.post(`/sessions/${sessionId}/notes`, { body, mentions })
    return response.data as ConversationNote
  },

  /** Out of the inbox's views until `until`, or until the customer writes again. */


  async reassignChat(sessionId: string, toUserId: string) {
    const response = await api.post(`/sessions/${sessionId}/reassign`, null, { params: { to_user_id: toUserId } })
    inboxChanged()
    return response.data as ChatDetail
  }
} 