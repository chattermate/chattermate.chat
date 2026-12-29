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

/** What a business taught one agent: when a visitor asks this, say that. */
export interface TaughtAnswer {
  id: string
  question: string
  answer: string
  /** Off: kept, but the AI doesn't use it */
  enabled: boolean
  /** Sent back with a change, so a teammate's newer one isn't overwritten */
  version: number
  updated_at: string
  updated_by_name: string | null
}

export interface TaughtAnswerLimits {
  question_chars: number
  answer_chars: number
  answers: number
  /** All switched-on text together */
  total_chars: number
}

export interface TaughtAnswerList {
  items: TaughtAnswer[]
  limits: TaughtAnswerLimits
}

export interface TaughtAnswerChange {
  question?: string
  answer?: string
  enabled?: boolean
}

/** An AI reply to improve: what the visitor said, and what the AI answered. */
export interface TeachDraft {
  question: string
  said: string
}

/** Why the server didn't save, in the codes the page acts on. */
export interface TeachRefusal {
  code: 'already_taught' | 'changed' | 'deleted' | 'other'
  message: string
  /** The answer in the way: the one already taught, or as it is now */
  current: TaughtAnswer | null
}
