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



import { computed } from 'vue'
import type { ReaderArticleSummary } from '@/types/helpCenterReader'
import { useHelpCenterReader } from './useHelpCenterReader'

/** The most articles listed at once in the inbox; searching narrows the rest. */
export const INBOX_MAX_ARTICLES = 20

/**
 * The help center's published articles as one list (not by topic), searched as
 * you type with the reader's own debounced search.
 */
export function useArticleSearch() {
  const { home, search, loading, error, load } = useHelpCenterReader()

  const matching = computed<ReaderArticleSummary[]>(() => (home.value?.topics ?? []).flatMap((topic) => topic.articles))
  const articles = computed(() => matching.value.slice(0, INBOX_MAX_ARTICLES))
  /** How many more match than are listed */
  const hidden = computed(() => Math.max(0, matching.value.length - INBOX_MAX_ARTICLES))

  return { articles, hidden, search, loading, error, load }
}
