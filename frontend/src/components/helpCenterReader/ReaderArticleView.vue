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
import { watch } from 'vue'
import { useRouter } from 'vue-router'
import { useReaderArticle } from '@/composables/useReaderArticle'
import { READER_PATH } from '@/utils/articleHtml'
import ArticleBody from './ArticleBody.vue'
import ReaderArticleList from './ReaderArticleList.vue'

const props = defineProps<{ slug: string }>()

const router = useRouter()
const { article, error, loading, load } = useReaderArticle()

watch(() => props.slug, load, { immediate: true })
</script>

<template>
  <article class="reader-article" :aria-busy="loading">
    <RouterLink class="reader-article__back" :to="READER_PATH">← All articles</RouterLink>

    <p v-if="error" class="reader-article__note reader-article__note--error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !article" class="reader-article__note">Loading…</p>

    <template v-if="article && !error">
      <div class="reader-article__card">
        <p class="reader-article__meta">
          <span v-if="article.category" class="reader-article__category">{{ article.category }}</span>
          <span>{{ article.read_time }}</span>
        </p>
        <h2 class="reader-article__title">{{ article.question }}</h2>
        <!-- Links to other articles stay in the dashboard instead of reloading the page -->
        <ArticleBody class="reader-article__body" :html="article.answer_html" @follow="router.push($event)" />
      </div>

      <section v-if="article.related.length" class="related" aria-labelledby="reader-related-title">
        <h3 id="reader-related-title" class="related__title">Related articles</h3>
        <ReaderArticleList :articles="article.related" />
      </section>
    </template>
  </article>
</template>

<style scoped>
.reader-article {
  display: flex;
  flex-direction: column;
  max-width: 760px;
}

.reader-article__back {
  align-self: flex-start;
  margin-bottom: 14px;
  padding: 4px 0;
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

.reader-article__card {
  padding: 28px 32px 30px;
  border: 1px solid var(--o08);
  border-radius: var(--radius-card-lg);
  background: var(--surface);
}

.reader-article__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--muted);
}

.reader-article__category {
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--o06);
  color: var(--text2);
  font-weight: 600;
  font-size: 12px;
}

.reader-article__title {
  margin: 0 0 18px;
  font-family: var(--font-display);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text);
}

.related {
  margin-top: 28px;
}

.related__title {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
}

@media (max-width: 640px) {
  .reader-article__card {
    padding: 20px 18px 22px;
  }

  .reader-article__title {
    font-size: 22px;
  }
}
</style>
