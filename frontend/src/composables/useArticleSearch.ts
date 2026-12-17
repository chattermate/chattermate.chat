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
import { helpCenterReaderService } from '@/services/helpCenterReader'
import type { ReaderArticleSummary } from '@/types/helpCenterReader'
import { useHelpCenterReader } from './useHelpCenterReader'

/** The most articles the picker lists at once; searching narrows the rest. */
export const PICKER_MAX_ARTICLES = 50

/**
 * The help center's published articles as one list to pick from, searched as
 * you type (the reader's own debounced search), and whether picking one
 * adds a link (the public site is live) or the answer as text.
 */
export function useArticleSearch() {
  const { home, search, searched, loading, error, load } = useHelpCenterReader()
  /** The public site's address, null while it is kept for the team, undefined until known */
  const siteUrl = ref<string | null | undefined>(undefined)

  /** The list on screen answers what is typed (no search is waiting or running) */
  const settled = computed(() => !loading.value && searched.value?.trim() === search.value.trim())

  const articles = computed<ReaderArticleSummary[]>(() =>
    (home.value?.topics ?? []).flatMap((topic) => topic.articles).slice(0, PICKER_MAX_ARTICLES)
  )

  async function loadSite() {
    try {
      siteUrl.value = await helpCenterReaderService.getSiteUrl()
    } catch {
      // Only the hint under the list depends on it
      siteUrl.value = undefined
    }
  }

  function start() {
    void load()
    void loadSite()
  }

  return { articles, search, settled, loading, error, siteUrl, load, start }
}
