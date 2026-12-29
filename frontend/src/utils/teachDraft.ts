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

// Shared by the dashboard and the chat widget (its preview offers the same button)

import type { TeachDraft } from '../types/taughtAnswers'

/** The button under an AI answer, wherever the business sees one */
export const IMPROVE_ANSWER = 'Improve this answer'

/** What the widget posts to the dashboard page that previews it, with the draft */
export const IMPROVE_ANSWER_MESSAGE = 'IMPROVE_ANSWER'

/** The query flag that makes a previewed widget offer the button */
export const TEACH_PARAM = 'teach'

interface Exchanged {
  message?: string | null
  message_type: string
  attributes?: Record<string, any> | null
}

/**
 * The exchange to improve at `index`: an AI answer and what the customer wrote
 * before it, a question or not ("too expensive"). Null when the message isn't
 * an AI answer to someone.
 */
export function teachDraftAt(messages: Exchanged[], index: number): TeachDraft | null {
  const reply = messages[index]
  const said = reply?.message?.trim()
  if (!said || reply.message_type !== 'bot' || reply.attributes?.source === 'system') return null
  for (let i = index - 1; i >= 0; i--) {
    const question = messages[i].message_type === 'user' && messages[i].message?.trim()
    if (question) return { question, said }
  }
  return null
}

/** The draft in a message a previewed widget posted, or null for anything else. */
export function postedTeachDraft(data: unknown): TeachDraft | null {
  const { type, question, said } = (data ?? {}) as Record<string, unknown>
  if (type !== IMPROVE_ANSWER_MESSAGE || typeof question !== 'string' || typeof said !== 'string') return null
  return { question, said }
}
