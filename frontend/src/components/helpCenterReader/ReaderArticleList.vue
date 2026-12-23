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
import type { ReaderArticleLink } from '@/types/helpCenterReader'
import { READER_PATH } from '@/utils/articleHtml'

// One card of article rows, used by the topic lists and by "Related articles"
defineProps<{ articles: Array<ReaderArticleLink & { excerpt?: string }> }>()

const articleLink = (slug: string) => `${READER_PATH}/a/${encodeURIComponent(slug)}`
</script>

<template>
  <ul class="article-list">
    <li v-for="article in articles" :key="article.slug">
      <RouterLink class="article-row" :to="articleLink(article.slug)">
        <span class="article-row__text">
          <span class="article-row__question">{{ article.question }}</span>
          <span v-if="article.excerpt" class="article-row__excerpt">{{ article.excerpt }}</span>
        </span>
        <svg class="article-row__chevron" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6" /></svg>
      </RouterLink>
    </li>
  </ul>
</template>

<style scoped>
.article-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid var(--o08);
  border-radius: var(--radius-card);
  background: var(--surface);
  overflow: hidden;
}

.article-list li + li {
  border-top: 1px solid var(--o06);
}

.article-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 18px;
  text-decoration: none;
  transition: background var(--transition-fast);
}

.article-row:hover {
  background: var(--o04);
}

.article-row:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 2px var(--ring-focus);
}

.article-row__text {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1;
}

.article-row__question {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text);
}

.article-row__excerpt {
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 1;
  line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.article-row__chevron {
  flex-shrink: 0;
  color: var(--faint);
  transition: transform var(--transition-fast), color var(--transition-fast);
}

.article-row:hover .article-row__chevron {
  color: var(--text2);
  transform: translateX(2px);
}

@media (max-width: 640px) {
  .article-row {
    padding: 13px 14px;
  }

  .article-row__excerpt {
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }
}

@media (prefers-reduced-motion: reduce) {
  .article-row,
  .article-row__chevron {
    transition: none;
  }

  .article-row:hover .article-row__chevron {
    transform: none;
  }
}
</style>
