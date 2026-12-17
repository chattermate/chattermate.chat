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
 * The help center's published articles to add to a reply, above the reply
 * box. Its search box takes focus: type to search, arrows move, Enter picks,
 * Escape closes. The line under the list says what picking adds: the
 * article's link while the help center is public, its answer as text while it
 * is kept for the team.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useArticleSearch } from '@/composables/useArticleSearch'
import { READER_SEARCH_MAX_CHARS } from '@/composables/useHelpCenterReader'
import type { ReaderArticleSummary } from '@/types/helpCenterReader'

defineProps<{
  /** The article being fetched to add, if one is */
  busySlug: string | null
}>()

const emit = defineEmits<{
  (e: 'pick', article: ReaderArticleSummary): void
  (e: 'close'): void
}>()

const { articles, search, settled, loading, error, siteUrl, load, start } = useArticleSearch()
const searchBox = ref<HTMLInputElement | null>(null)
const highlighted = ref(0)
/** Enter was pressed while a search was on its way: pick its top result when it lands */
const pickWhenSettled = ref(false)

watch(articles, () => { highlighted.value = 0 })
watch(settled, (isSettled) => {
  if (!isSettled || !pickWhenSettled.value) return
  pickWhenSettled.value = false
  pickHighlighted()
})
// A failed search has nothing to pick
watch(error, (message) => { if (message) pickWhenSettled.value = false })

const hint = computed(() => {
  if (siteUrl.value === undefined) return ''
  return siteUrl.value ? 'Adds the article’s link.' : 'Adds the answer as text. Your help center is team-only.'
})

function move(step: number) {
  const count = articles.value.length
  if (count) highlighted.value = (highlighted.value + step + count) % count
}

function pickHighlighted() {
  const article = articles.value[highlighted.value]
  if (article) emit('pick', article)
}

function onSearchKeydown(event: KeyboardEvent) {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    pickWhenSettled.value = false
    move(event.key === 'ArrowDown' ? 1 : -1)
  } else if (event.key === 'Enter') {
    event.preventDefault()
    // The list still answers an earlier search: wait for the one typed
    if (settled.value) pickHighlighted()
    else pickWhenSettled.value = true
  }
}

/** Escape closes it from anywhere inside (the search box or Try again) */
function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  event.preventDefault()
  event.stopPropagation()
  emit('close')
}

onMounted(async () => {
  start()
  await nextTick()
  searchBox.value?.focus()
})
</script>

<template>
  <div class="picker" role="dialog" aria-label="Help center articles" @keydown="onKeydown">
    <input
      ref="searchBox"
      v-model="search"
      type="search"
      class="search"
      placeholder="Search help center articles"
      aria-label="Search help center articles"
      aria-controls="help-article-options"
      :aria-activedescendant="articles.length ? `help-article-${highlighted}` : undefined"
      :maxlength="READER_SEARCH_MAX_CHARS"
      @keydown="onSearchKeydown"
    />
    <ul
      v-if="articles.length"
      id="help-article-options"
      class="options"
      role="listbox"
      aria-label="Help center articles"
      :aria-busy="loading"
    >
      <li
        v-for="(article, index) in articles"
        :id="`help-article-${index}`"
        :key="article.slug"
        role="option"
        class="option"
        :aria-selected="index === highlighted"
        :aria-disabled="busySlug !== null"
        @mousedown.prevent="emit('pick', article)"
        @mouseenter="highlighted = index"
      >
        <span class="line">
          <span class="title">{{ article.question }}</span>
          <span v-if="busySlug === article.slug" class="adding">Adding…</span>
        </span>
        <span v-if="article.excerpt" class="preview">{{ article.excerpt }}</span>
      </li>
    </ul>
    <div v-else-if="error" class="empty" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="retry" @click="load">Try again</button>
    </div>
    <p v-else class="empty" aria-live="polite">
      <template v-if="loading">Loading…</template>
      <template v-else-if="search.trim()">No article matches “{{ search.trim() }}”.</template>
      <template v-else>No published articles yet.</template>
    </p>
    <p v-if="hint && articles.length" class="hint">{{ hint }}</p>
  </div>
</template>

<style scoped>
.picker {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: calc(100% + 6px);
  z-index: var(--z-dropdown, 50);
  max-width: 480px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
  border-radius: 12px;
  border: 1px solid var(--o10);
  background: var(--surface);
  box-shadow: var(--shadow-md, 0 8px 24px rgba(0, 0, 0, 0.3));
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

.options {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 260px;
  overflow-y: auto;
}

.option {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 7px 8px;
  border-radius: 8px;
  cursor: pointer;
}

.option[aria-selected='true'] {
  background: var(--o08);
}

.option[aria-disabled='true'] {
  cursor: progress;
}

.line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}

.adding {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--muted2);
}

.preview {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--muted);
}

.empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 4px 6px;
  font-size: 13px;
  color: var(--muted);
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

.retry:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: 2px;
  border-radius: 4px;
}

.hint {
  margin: 0 6px 2px;
  font-size: 11px;
  color: var(--muted2);
}
</style>
