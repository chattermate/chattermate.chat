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

import { describe, expect, it } from 'vitest'
import { postedTeachDraft, teachDraftAt } from '@/utils/teachDraft'

describe('the exchange to improve', () => {
  it('pairs each AI answer with what the customer wrote just before it, to improve', () => {
    const chat = [
      { message_type: 'bot', message: 'Hi! How can I help?' },
      { message_type: 'user', message: 'What does it cost?' },
      { message_type: 'bot', message: '$20' },
      { message_type: 'user', message: 'too expensive' },
      { message_type: 'bot', message: 'I see.' },
      { message_type: 'bot', message: 'The chat was closed.', attributes: { source: 'system' } },
      { message_type: 'agent', message: 'Hello, I am Maya.' },
      { message_type: 'bot', message: '  ' },
    ]
    expect(chat.map((_, i) => teachDraftAt(chat, i))).toEqual([
      null, null, { question: 'What does it cost?', said: '$20' },
      null, { question: 'too expensive', said: 'I see.' }, null, null, null,
    ])
  })

  it('has nothing to improve at a place outside the chat', () => {
    expect(teachDraftAt([], -1)).toBeNull()
  })
})

describe('a draft the previewed widget posts', () => {
  it('is read, and nothing else is', () => {
    expect(postedTeachDraft({ type: 'IMPROVE_ANSWER', question: 'Price?', said: '$20', extra: 1 })).toEqual({ question: 'Price?', said: '$20' })
    for (const other of [null, undefined, 'IMPROVE_ANSWER', {}, { type: 'WIDGET_CLOSE' }, { type: 'IMPROVE_ANSWER', question: 1, said: 'x' }, { type: 'IMPROVE_ANSWER', question: 'x' }]) {
      expect(postedTeachDraft(other)).toBeNull()
    }
  })
})
