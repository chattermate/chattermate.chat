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



import { onBeforeUnmount, onMounted, ref } from 'vue'
import { helpCenterReaderService } from '@/services/helpCenterReader'

/** How long one answer to "are there articles to insert?" is reused across chats. */
export const ARTICLES_CHECK_TTL_MS = 5 * 60_000

interface Check {
  at: number
  answer: Promise<boolean>
}

let checked: Check | null = null

/**
 * Whether the org's help center has published articles the member can read
 * (false without a help center, on a plan without one, or when the check
 * fails). Asked once per few minutes, not once per opened chat.
 */
export function helpCenterHasArticles(now = Date.now()): Promise<boolean> {
  if (!checked || now - checked.at > ARTICLES_CHECK_TTL_MS) {
    const entry: Check = {
      at: now,
      answer: helpCenterReaderService.getHome()
        .then((home) => home.topics.some((topic) => topic.articles.length > 0))
        .catch(() => {
          // A failed check is not an answer: the next chat asks again
          if (checked === entry) checked = null
          return false
        }),
    }
    checked = entry
  }
  return checked.answer
}

/** Forgets the last answer (tests; or after the help center changes). */
export function forgetHelpCenterArticles() {
  checked = null
}

/** `available` turns true once the help center is known to have articles. */
export function useHelpCenterArticlesAvailable() {
  const available = ref(false)
  let active = true
  onMounted(async () => {
    const answer = await helpCenterHasArticles()
    if (active) available.value = answer
  })
  onBeforeUnmount(() => { active = false })
  return { available }
}
