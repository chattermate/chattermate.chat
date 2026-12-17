<!--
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
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { helpCenterReaderService } from '@/services/helpCenterReader'
import type { ReaderArticle } from '@/types/helpCenterReader'
import { apiErrorMessage } from '@/utils/apiError'
import { READER_PATH, readerLink, sanitizeArticleHtml } from '@/utils/articleHtml'

const props = defineProps<{ slug: string }>()

const router = useRouter()
const article = ref<ReaderArticle | null>(null)
const error = ref('')
const loading = ref(true)
let latest = 0

const body = computed(() => (article.value ? sanitizeArticleHtml(article.value.answer_html) : ''))
const articleLink = (slug: string) => `${READER_PATH}/a/${encodeURIComponent(slug)}`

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

/** Links to other articles stay in the dashboard instead of reloading the page. */
function followLink(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return
  const anchor = (event.target as Element | null)?.closest('a')
  const to = readerLink(anchor?.getAttribute('href'))
  if (!to) return
  event.preventDefault()
  router.push(to)
}

watch(() => props.slug, load, { immediate: true })
</script>

<template>
  <article class="reader-article" :aria-busy="loading">
    <RouterLink class="reader-article__back" :to="READER_PATH">← All articles</RouterLink>

    <p v-if="error" class="reader-article__note reader-article__note--error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !article" class="reader-article__note">Loading…</p>

    <template v-if="article && !error">
      <p class="reader-article__meta">
        <span v-if="article.category">{{ article.category }}</span>
        <span>{{ article.read_time }}</span>
      </p>
      <h2 class="reader-article__title">{{ article.question }}</h2>
      <!-- Sanitized twice: on the server and by sanitizeArticleHtml -->
      <div class="reader-article__body" @click="followLink" v-html="body" />

      <section v-if="article.related.length" class="related" aria-labelledby="reader-related-title">
        <h3 id="reader-related-title" class="related__title">Related articles</h3>
        <ul class="related__list">
          <li v-for="other in article.related" :key="other.slug">
            <RouterLink :to="articleLink(other.slug)">{{ other.question }}</RouterLink>
          </li>
        </ul>
      </section>
    </template>
  </article>
</template>

<style scoped>
.reader-article {
  display: flex;
  flex-direction: column;
}

.reader-article__back {
  align-self: flex-start;
  margin-bottom: 18px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text2);
  text-decoration: none;
}

.reader-article__back:hover {
  color: var(--text);
}

.reader-article__note {
  margin: 0;
  font-size: 14px;
  color: var(--muted);
}

.reader-article__note--error {
  color: var(--c-coral);
}

.reader-article__meta {
  display: flex;
  gap: 12px;
  margin: 0 0 8px;
  font-size: 13px;
  color: var(--muted);
}

.reader-article__title {
  margin: 0 0 18px;
  font-family: var(--font-display);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text);
}

.reader-article__body {
  font-size: 15px;
  line-height: 1.7;
  color: var(--text2);
  overflow-wrap: anywhere;
}

.reader-article__body :deep(h2),
.reader-article__body :deep(h3),
.reader-article__body :deep(h4) {
  margin: 1.4em 0 0.5em;
  color: var(--text);
  line-height: 1.3;
}

.reader-article__body :deep(p),
.reader-article__body :deep(ul),
.reader-article__body :deep(ol),
.reader-article__body :deep(blockquote),
.reader-article__body :deep(pre),
.reader-article__body :deep(table) {
  margin: 0 0 1em;
}

.reader-article__body :deep(a) {
  color: var(--c-teal);
}

.reader-article__body :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 10px;
  border: 1px solid var(--o08);
}

.reader-article__body :deep(code) {
  font-family: var(--font-mono);
  font-size: 0.9em;
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--o05);
}

.reader-article__body :deep(pre) {
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--o05);
  overflow-x: auto;
}

.reader-article__body :deep(pre code) {
  padding: 0;
  background: none;
}

.reader-article__body :deep(blockquote) {
  padding-left: 14px;
  border-left: 3px solid var(--o14);
  color: var(--muted);
}

.reader-article__body :deep(table) {
  display: block;
  overflow-x: auto;
  border-collapse: collapse;
}

.reader-article__body :deep(th),
.reader-article__body :deep(td) {
  padding: 6px 10px;
  border: 1px solid var(--o12);
  text-align: left;
}

.related {
  margin-top: 28px;
  padding-top: 18px;
  border-top: 1px solid var(--o08);
}

.related__title {
  margin: 0 0 10px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
}

.related__list {
  margin: 0;
  padding-left: 18px;
  font-size: 14.5px;
  line-height: 1.9;
}

.related__list a {
  color: var(--c-teal);
  text-decoration: none;
}

.related__list a:hover {
  text-decoration: underline;
}
</style>
