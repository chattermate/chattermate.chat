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


import { onBeforeUnmount, ref, watch } from 'vue'
import { helpCenterReaderService } from '@/services/helpCenterReader'
import type { ReaderHome } from '@/types/helpCenterReader'
import { apiErrorMessage } from '@/utils/apiError'

/** Typing pauses this long before the articles are searched. */
export const READER_SEARCH_DELAY_MS = 300
/** The longest search the server takes (SEARCH_MAX_CHARS in api/help_center/reader.py). */
export const READER_SEARCH_MAX_CHARS = 200

/**
 * The reader's articles and search. A reply that arrives after a newer search
 * started is dropped, so a slow first search never overwrites the latest.
 */
export function useHelpCenterReader() {
  const home = ref<ReaderHome | null>(null)
  const search = ref('')
  const loading = ref(true)
  const error = ref('')
  /** The search the shown articles answer; differs from `search` while one is pending */
  const searched = ref<string | null>(null)
  let latest = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  async function load() {
    const request = ++latest
    const query = search.value
    loading.value = true
    try {
      const found = await helpCenterReaderService.getHome(query)
      if (request !== latest) return
      home.value = found
      searched.value = query
      error.value = ''
    } catch (failure) {
      if (request !== latest) return
      // No results from an earlier search under the error, as if they answered this one
      home.value = null
      error.value = apiErrorMessage(failure, 'Could not load the help center. Please try again.')
    } finally {
      if (request === latest) loading.value = false
    }
  }

  watch(search, () => {
    clearTimeout(timer)
    timer = setTimeout(load, READER_SEARCH_DELAY_MS)
  })
  onBeforeUnmount(() => clearTimeout(timer))

  return { home, search, searched, loading, error, load }
}
