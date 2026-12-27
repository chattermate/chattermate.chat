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

import { computed, ref } from 'vue'
import { taughtAnswersService, teachRefusal } from '@/services/taughtAnswers'
import type { TaughtAnswer, TaughtAnswerLimits, TeachDraft, TeachRefusal } from '@/types/taughtAnswers'

interface TeachFormStart {
  /** The answer being edited; none when teaching a new one */
  taught?: TaughtAnswer | null
  /** The AI reply being improved */
  draft?: TeachDraft | null
  limits?: TaughtAnswerLimits | null
}

/** How many characters are over a limit, counted as the server does (an emoji is
 * one); 0 when it fits or isn't known yet */
const over = (text: string, limit: number | undefined) => (limit ? Math.max(0, [...text.trim()].length - limit) : 0)

/** The question and answer someone is writing, and saving them. The text stays
 * whatever happens: a failed or refused save never loses it. */
export function useTeachForm(agentId: () => string, start: TeachFormStart) {
  const editing = ref<TaughtAnswer | null>(start.taught ?? null)
  const limits = ref<TaughtAnswerLimits | null>(start.limits ?? null)
  const first = { question: start.taught?.question ?? start.draft?.question ?? '', answer: start.taught?.answer ?? '' }
  const question = ref(first.question)
  const answer = ref(first.answer)
  const saving = ref(false)
  /** Taking the place of an answer that was off: a new answer is meant to be used.
   * Kept until a save works, however many tries that takes */
  const switchOn = ref(false)
  const refusal = ref<TeachRefusal | null>(null)

  const questionOver = computed(() => over(question.value, limits.value?.question_chars))
  const answerOver = computed(() => over(answer.value, limits.value?.answer_chars))
  const canSave = computed(() => !saving.value && !!question.value.trim() && !!answer.value.trim()
    && !questionOver.value && !answerOver.value)
  const changed = computed(() => question.value !== first.question || answer.value !== first.answer)

  /** Replacing the one already taught: not while editing another, which would
   * leave two answers for one question */
  const canReplace = computed(() => !!refusal.value?.current
    && (refusal.value.code === 'changed' || (refusal.value.code === 'already_taught' && !editing.value)))

  /** The limits, when the page that opened the form doesn't have them. Without
   * them the server still checks, so a failed load is not worth a message. */
  async function loadLimits() {
    if (limits.value) return
    try {
      limits.value = (await taughtAnswersService.list(agentId())).limits
    } catch {
      limits.value = null
    }
  }

  /** The saved answer, or null when it was refused (see `refusal`). */
  async function save(): Promise<TaughtAnswer | null> {
    if (!canSave.value) return null
    saving.value = true
    refusal.value = null
    const text = { question: question.value.trim(), answer: answer.value.trim() }
    try {
      return editing.value
        ? await taughtAnswersService.change(agentId(), editing.value, { ...text, ...(switchOn.value ? { enabled: true } : {}) })
        : await taughtAnswersService.teach(agentId(), text.question, text.answer)
    } catch (error) {
      refusal.value = teachRefusal(error, 'Not saved. Your text is still here. Try again.')
      return null
    } finally {
      saving.value = false
    }
  }

  /** Save over the answer that is in the way. */
  async function replaceCurrent(): Promise<TaughtAnswer | null> {
    if (!canReplace.value) return null
    if (refusal.value?.code === 'already_taught') switchOn.value = true
    editing.value = refusal.value?.current ?? null
    return save()
  }

  /** Someone deleted the answer being edited: teach the text again. */
  async function saveAsNew(): Promise<TaughtAnswer | null> {
    editing.value = null
    return save()
  }

  return {
    editing, question, answer, saving, refusal, questionOver, answerOver, canSave, changed, canReplace,
    loadLimits, save, replaceCurrent, saveAsNew,
  }
}
