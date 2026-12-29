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
 * An unsaved text as its reader will see it, an article unless `renderer` says
 * otherwise: the server turns the Markdown into HTML, so videos, links and what
 * gets stripped are never a guess.
 */
import { onBeforeUnmount, ref, watch } from 'vue'
import ArticleBody from '@/components/helpCenterReader/ArticleBody.vue'
import { faqService } from '@/services/faq'

const props = defineProps<{
  markdown: string
  renderer?: (markdown: string, signal: AbortSignal) => Promise<string>
}>()

const previewArticle = (markdown: string, signal: AbortSignal) => faqService.previewArticle(markdown, signal)

const html = ref('')
const state = ref<'loading' | 'ready' | 'error'>('loading')
let request: AbortController | null = null

async function render() {
  request?.abort()
  if (!props.markdown.trim()) {
    html.value = ''
    state.value = 'ready'
    return
  }
  const current = (request = new AbortController())
  state.value = 'loading'
  try {
    const rendered = await (props.renderer ?? previewArticle)(props.markdown, current.signal)
    if (current.signal.aborted) return
    html.value = rendered
    state.value = 'ready'
  } catch {
    if (!current.signal.aborted) state.value = 'error'
  }
}

watch(() => props.markdown, render, { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <div class="article-preview" role="region" aria-label="Answer preview" :aria-busy="state === 'loading'">
    <p v-if="state === 'error'" class="article-preview__note" role="alert">
      Couldn't load the preview.
      <button type="button" class="article-preview__retry" @click="render">Try again</button>
    </p>
    <p v-else-if="state === 'loading'" class="article-preview__note">Loading preview…</p>
    <p v-else-if="!html" class="article-preview__note">Nothing to preview yet.</p>
    <ArticleBody v-else :html="html" />
  </div>
</template>

<style scoped>
.article-preview {
  box-sizing: border-box;
  min-height: 240px;
  max-height: 60vh;
  padding: 14px;
  overflow-y: auto;
}

.article-preview__note {
  margin: 0;
  font-size: 13.5px;
  color: var(--muted);
}

.article-preview__retry {
  padding: 0;
  background: none;
  border: none;
  color: var(--c-teal);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
</style>
