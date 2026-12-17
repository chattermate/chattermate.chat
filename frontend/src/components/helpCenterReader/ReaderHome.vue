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
import { onMounted } from 'vue'
import type { ReaderTopic } from '@/types/helpCenterReader'
import { READER_PATH } from '@/utils/articleHtml'
import { useHelpCenterReader } from '@/composables/useHelpCenterReader'
import ReaderAsk from './ReaderAsk.vue'

// Named for the page's KeepAlive
defineOptions({ name: 'ReaderHome' })

const { home, search, loading, error, load } = useHelpCenterReader()

const articleLink = (slug: string) => `${READER_PATH}/a/${encodeURIComponent(slug)}`
const articleCount = (topic: ReaderTopic) =>
  topic.articles.length === 1 ? '1 article' : `${topic.articles.length} articles`

onMounted(load)
</script>

<template>
  <div class="reader-home">
    <input
      v-model="search"
      class="reader-home__search"
      type="search"
      maxlength="200"
      placeholder="Search articles"
      aria-label="Search help center articles"
    />

    <ReaderAsk v-if="home?.can_ask" />

    <p v-if="error" class="reader-home__note reader-home__note--error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !home" class="reader-home__note">Loading articles…</p>
    <p v-else-if="home && !home.topics.length" class="reader-home__note">
      {{ search.trim() ? 'No articles match your search.' : 'No articles are published yet.' }}
    </p>

    <section
      v-for="topic in home?.topics ?? []"
      :key="topic.name"
      class="topic"
      :style="{ '--topic-color': topic.color }"
      :aria-label="topic.name"
    >
      <h2 class="topic__name">
        {{ topic.name }}
        <span class="topic__count">{{ articleCount(topic) }}</span>
      </h2>
      <ul class="topic__articles">
        <li v-for="article in topic.articles" :key="article.slug">
          <RouterLink class="article-link" :to="articleLink(article.slug)">
            <span class="article-link__question">{{ article.question }}</span>
            <span v-if="article.excerpt" class="article-link__excerpt">{{ article.excerpt }}</span>
          </RouterLink>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.reader-home {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.reader-home__search {
  width: 100%;
  padding: 12px 14px;
  border: 1px solid var(--o14);
  border-radius: 12px;
  background: var(--surface);
  color: var(--text);
  font: inherit;
  font-size: 15px;
}

.reader-home__note {
  margin: 0;
  font-size: 14px;
  color: var(--muted);
}

.reader-home__note--error {
  color: var(--c-coral);
}

.topic {
  border-top: 3px solid var(--topic-color);
  padding-top: 14px;
}

.topic__name {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin: 0 0 8px;
  font-size: 17px;
  font-weight: 700;
  color: var(--text);
}

.topic__count {
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
}

.topic__articles {
  list-style: none;
  margin: 0;
  padding: 0;
}

.article-link {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px 12px;
  margin: 0 -12px;
  border-radius: 10px;
  text-decoration: none;
  transition: background var(--transition-fast);
}

.article-link:hover,
.article-link:focus-visible {
  background: var(--o05);
}

.article-link__question {
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
}

.article-link__excerpt {
  font-size: 13.5px;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
