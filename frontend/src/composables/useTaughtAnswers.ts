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
import { apiErrorMessage } from '@/utils/apiError'
import type { TaughtAnswer, TaughtAnswerLimits } from '@/types/taughtAnswers'

/** The answers one agent was taught, for its Train your AI tab. */
export function useTaughtAnswers(agentId: () => string) {
  const answers = ref<TaughtAnswer[]>([])
  const limits = ref<TaughtAnswerLimits | null>(null)
  const loading = ref(false)
  const loadError = ref<string | null>(null)
  /** The answers with a change on its way */
  const busy = ref<Set<string>>(new Set())

  const full = computed(() => !!limits.value && answers.value.length >= limits.value.answers)

  async function load() {
    loading.value = true
    loadError.value = null
    try {
      const result = await taughtAnswersService.list(agentId())
      answers.value = result.items
      limits.value = result.limits
    } catch (error) {
      loadError.value = apiErrorMessage(error, 'We could not load your answers.')
    } finally {
      loading.value = false
    }
  }

  /** Put a saved answer in the list: in its place, or at the end when new. */
  function keep(saved: TaughtAnswer) {
    const known = answers.value.some((a) => a.id === saved.id)
    answers.value = known ? answers.value.map((a) => (a.id === saved.id ? saved : a)) : [...answers.value, saved]
  }

  function drop(id: string) {
    answers.value = answers.value.filter((a) => a.id !== id)
  }

  /** Run one change on an answer. A refusal first brings the row up to date,
   * then throws with a readable message. */
  async function run(taught: TaughtAnswer, change: () => Promise<void>, fallback: string) {
    busy.value = new Set(busy.value).add(taught.id)
    try {
      await change()
    } catch (error) {
      const refusal = teachRefusal(error, fallback)
      if (refusal.code === 'deleted') drop(taught.id)
      else if (refusal.code === 'changed' && refusal.current) keep(refusal.current)
      throw new Error(refusal.message)
    } finally {
      const left = new Set(busy.value)
      left.delete(taught.id)
      busy.value = left
    }
  }

  const setEnabled = (taught: TaughtAnswer, enabled: boolean) => run(taught, async () => {
    keep(await taughtAnswersService.change(agentId(), taught, { enabled }))
  }, 'Not saved. Try again.')

  const remove = (taught: TaughtAnswer) => run(taught, async () => {
    await taughtAnswersService.remove(agentId(), taught.id)
    drop(taught.id)
  }, 'Not deleted. Try again.')

  return { answers, limits, full, loading, loadError, busy, load, keep, setEnabled, remove }
}
