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



import { ref } from 'vue'
import { helpCenterReaderService } from '@/services/helpCenterReader'
import type { ReaderArticle } from '@/types/helpCenterReader'
import { apiErrorMessage } from '@/utils/apiError'

/**
 * One help center article for the team, by slug. A reply that arrives after a
 * newer article was asked for is dropped, so a slow first click never shows
 * over the article picked last.
 */
export function useReaderArticle() {
  const article = ref<ReaderArticle | null>(null)
  const error = ref('')
  const loading = ref(false)
  let latest = 0

  async function load(slug: string) {
    const request = ++latest
    loading.value = true
    error.value = ''
    try {
      const found = await helpCenterReaderService.getArticle(slug)
      if (request === latest) article.value = found
    } catch (failure: any) {
      if (request !== latest) return
      article.value = null
      error.value = failure?.response?.status === 404
        ? 'This article is not published, or it was removed.'
        : apiErrorMessage(failure, 'Could not load the article. Please try again.')
    } finally {
      if (request === latest) loading.value = false
    }
  }

  return { article, error, loading, load }
}
