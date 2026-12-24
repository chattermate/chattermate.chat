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
 * A help center article's body, sanitized (on the server, and again here by
 * sanitizeArticleHtml) and styled for reading. A click on a link to another
 * article is handed to the parent as its dashboard path instead of loading the
 * page; other links open in a new tab.
 */
import { computed } from 'vue'
import { readerLink, sanitizeArticleHtml } from '@/utils/articleHtml'

const props = defineProps<{
  html: string
  /** Smaller type, for a narrow panel */
  compact?: boolean
}>()

const emit = defineEmits<{ (e: 'follow', path: string): void }>()

const body = computed(() => sanitizeArticleHtml(props.html))

function onClick(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return
  const anchor = (event.target as Element | null)?.closest('a')
  const to = readerLink(anchor?.getAttribute('href'))
  if (!to) return
  event.preventDefault()
  emit('follow', to)
}
</script>

<template>
  <div class="article-body" :class="{ compact }" @click="onClick" v-html="body" />
</template>

<style scoped>
.article-body {
  font-size: 15px;
  line-height: 1.7;
  color: var(--text2);
  overflow-wrap: anywhere;
}

.article-body.compact {
  font-size: 13px;
  line-height: 1.6;
}

.article-body :deep(h2),
.article-body :deep(h3),
.article-body :deep(h4) {
  margin: 1.4em 0 0.5em;
  color: var(--text);
  line-height: 1.3;
}

.article-body.compact :deep(h2),
.article-body.compact :deep(h3),
.article-body.compact :deep(h4) {
  font-size: 14px;
}

.article-body :deep(p),
.article-body :deep(ul),
.article-body :deep(ol),
.article-body :deep(blockquote),
.article-body :deep(pre),
.article-body :deep(table) {
  margin: 0 0 1em;
}

/* The dashboard's reset takes these away */
.article-body :deep(ul),
.article-body :deep(ol) {
  padding-left: 1.5em;
}

.article-body :deep(strong),
.article-body :deep(b) {
  color: var(--text);
  font-weight: var(--font-weight-semibold);
}

.article-body :deep(a) {
  color: var(--c-teal);
}

.article-body :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 10px;
  border: 1px solid var(--o08);
}

.article-body :deep(iframe),
.article-body :deep(video) {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  margin-bottom: 8px;
  border: 1px solid var(--o08);
  border-radius: 10px;
  background: var(--o05);
}

.article-body :deep(code) {
  font-family: var(--font-mono);
  font-size: 0.9em;
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--o05);
}

.article-body :deep(pre) {
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--o05);
  overflow-x: auto;
}

.article-body :deep(pre code) {
  padding: 0;
  background: none;
}

.article-body :deep(blockquote) {
  padding-left: 14px;
  border-left: 3px solid var(--o14);
  color: var(--muted);
}

.article-body :deep(table) {
  display: block;
  overflow-x: auto;
  border-collapse: collapse;
}

.article-body :deep(th),
.article-body :deep(td) {
  padding: 6px 10px;
  border: 1px solid var(--o12);
  text-align: left;
}
</style>
