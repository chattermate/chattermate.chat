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
-->



<script setup lang="ts">
/**
 * The help center in the inbox's details panel: search the published articles,
 * open one to read it in full, then add it to the reply, add its link or copy
 * it (HelpCenterArticle). Shown only when the help center has published
 * articles. The reply box's help center button opens the panel here, with the
 * search focused.
 */
import { nextTick, ref, watch } from 'vue'
import { useArticleSearch } from '@/composables/useArticleSearch'
import { useHelpCenterArticlesAvailable } from '@/composables/useHelpCenterArticlesAvailable'
import { READER_SEARCH_MAX_CHARS } from '@/composables/useHelpCenterReader'
import DetailsSection from './DetailsSection.vue'
import HelpCenterArticle from './HelpCenterArticle.vue'
import { useInboxHelpCenter } from './inboxHelpCenter'

const emit = defineEmits<{
  /** Text went into the reply */
  (e: 'inserted'): void
}>()

const { available } = useHelpCenterArticlesAvailable()
const { articles, hidden, search, loading, error, load } = useArticleSearch()
const helpCenter = useInboxHelpCenter()
const openSlug = ref<string | null>(null)
const searchBox = ref<HTMLInputElement | null>(null)
let loaded = false

watch(available, (isAvailable) => {
  if (isAvailable && !loaded) {
    loaded = true
    void load()
  }
}, { immediate: true })

async function focusSearch() {
  await nextTick()
  searchBox.value?.focus()
}

function backToList() {
  openSlug.value = null
  void focusSearch()
}

// The reply box's button asked for the help center
watch(
  () => !!helpCenter?.focusRequested.value && available.value,
  (requested) => {
    if (!requested || !helpCenter) return
    helpCenter.focusRequested.value = false
    openSlug.value = null
    void focusSearch()
  },
  { immediate: true },
)
</script>

<template>
  <DetailsSection v-if="available" heading="Help center">
    <HelpCenterArticle
      v-if="openSlug"
      :slug="openSlug"
      @back="backToList"
      @open="openSlug = $event"
      @inserted="emit('inserted')"
    />
    <div v-else class="hc-list">
      <input
        ref="searchBox"
        v-model="search"
        type="search"
        class="search"
        placeholder="Search articles"
        aria-label="Search help center articles"
        :maxlength="READER_SEARCH_MAX_CHARS"
      />
      <ul v-if="articles.length" class="articles" aria-label="Help center articles" :aria-busy="loading">
        <li v-for="article in articles" :key="article.slug">
          <button type="button" class="article" @click="openSlug = article.slug">
            <span class="question">{{ article.question }}</span>
            <span v-if="article.excerpt" class="excerpt">{{ article.excerpt }}</span>
          </button>
        </li>
      </ul>
      <div v-else-if="error" class="note error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="retry" @click="load">Try again</button>
      </div>
      <p v-else class="note" aria-live="polite">
        <template v-if="loading">Loading…</template>
        <template v-else-if="search.trim()">No article matches “{{ search.trim() }}”.</template>
        <template v-else>No published articles yet.</template>
      </p>
      <p v-if="hidden && articles.length" class="note">{{ hidden }} more. Search to find them.</p>
    </div>
  </DetailsSection>
</template>

<style scoped>
.hc-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.search {
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--o10);
  background: var(--o04);
  color: var(--text);
  font: inherit;
  font-size: 13px;
  outline: 0;
}

.search:focus {
  border-color: var(--accent-border);
}

.articles {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}

.article {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 7px 8px;
  border: 0;
  border-radius: 8px;
  background: none;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.article:hover {
  background: var(--o06);
}

.article:focus-visible,
.retry:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: 1px;
}

.question {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--text);
  overflow-wrap: anywhere;
}

.excerpt {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--muted);
}

.note {
  margin: 0 2px;
  font-size: 12px;
  color: var(--muted);
}

.note.error {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  color: var(--c-coral);
}

.retry {
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent-ink);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
</style>
