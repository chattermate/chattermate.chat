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
import { alreadyShown } from '@/composables/useWidgetSocket'
import type { Message } from '@/types/chat'

/** History loaded after a live reply doesn't show that reply twice. */
describe('widget: merging the chat history', () => {
  const msg = (extra: Partial<Message>): Message =>
    ({ message: 'Hello from our workflow.', message_type: 'bot', created_at: '', session_id: '', ...extra }) as Message

  it('knows a live reply by its row id, though the two copies carry different times', () => {
    const live = msg({ id: 7, created_at: '2026-12-06T12:00:00.123Z' })
    const fromHistory = msg({ id: 7, created_at: '2026-12-06T12:00:00.098000' })
    expect(alreadyShown([live], fromHistory)).toBe(true)
  })

  it('keeps another message with the same words', () => {
    expect(alreadyShown([msg({ id: 7, created_at: 'a' })], msg({ id: 8, created_at: 'b' }))).toBe(false)
  })

  it('still knows a message without an id by its words and time', () => {
    expect(alreadyShown([msg({ created_at: 'a' })], msg({ created_at: 'a' }))).toBe(true)
    expect(alreadyShown([msg({ created_at: 'a' })], msg({ created_at: 'b' }))).toBe(false)
  })
})
