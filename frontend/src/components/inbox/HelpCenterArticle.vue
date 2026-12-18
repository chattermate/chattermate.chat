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
 * One help center article, read in full in the details panel, with what the
 * agent can do with it: add the answer to the reply as plain text, add its
 * link (only while the help center is public, so a customer never gets a link
 * that won't open), or copy the text. Nothing is sent: it lands in the reply
 * box to edit before Send.
 */
import { computed, nextTick, ref, watch } from 'vue'
import ArticleBody from '@/components/helpCenterReader/ArticleBody.vue'
import { useCopyFeedback } from '@/composables/useCopyFeedback'
import { useReaderArticle } from '@/composables/useReaderArticle'
import { READER_PATH } from '@/utils/articleHtml'
import { articleHtmlToText, articleLinkText } from '@/utils/articleText'
import { useInboxHelpCenter } from './inboxHelpCenter'

const ARTICLE_PATH = `${READER_PATH}/a/`

const props = defineProps<{ slug: string }>()

const emit = defineEmits<{
  (e: 'back'): void
  /** Another article, from a link in this one */
  (e: 'open', slug: string): void
  /** Text went into the reply */
  (e: 'inserted'): void
}>()

const { article, error, loading, load } = useReaderArticle()
const helpCenter = useInboxHelpCenter()
const canAdd = computed(() => !!helpCenter?.reply.value?.ready.value)
const { copied, copy } = useCopyFeedback()

const title = ref<HTMLElement | null>(null)

watch(() => props.slug, load, { immediate: true })
// The list item that opened it is gone: keyboard and screen reader users land on the title
watch(() => article.value?.slug, async (slug) => {
  if (!slug) return
  await nextTick()
  title.value?.focus()
})

const plainText = computed(() => (article.value ? articleHtmlToText(article.value.answer_html) : ''))
const publicUrl = computed(() => article.value?.public_url || null)

async function addToReply(text: string) {
  const target = helpCenter?.reply.value
  if (!target?.ready.value || !text) return
  await target.insert(text)
  emit('inserted')
}

function addLink() {
  if (article.value && publicUrl.value) void addToReply(articleLinkText({ ...article.value, public_url: publicUrl.value }))
}

function follow(path: string) {
  if (path.startsWith(ARTICLE_PATH)) emit('open', decodeURIComponent(path.slice(ARTICLE_PATH.length)))
  else emit('back')
}
</script>

<template>
  <div class="hc-article" :aria-busy="loading">
    <button type="button" class="back" @click="emit('back')">← All articles</button>

    <div v-if="error" class="note error" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="link" @click="load(slug)">Try again</button>
    </div>
    <p v-else-if="loading && !article" class="note">Loading…</p>

    <template v-if="article && !error">
      <h4 ref="title" class="title" tabindex="-1">{{ article.question }}</h4>
      <p class="meta">
        <span v-if="article.category">{{ article.category }} · </span>{{ article.read_time }}
      </p>
      <ArticleBody class="body" :html="article.answer_html" compact @follow="follow" />

      <div class="actions" role="group" aria-label="Use this article">
        <button
          type="button"
          class="action primary"
          :disabled="!canAdd || !plainText"
          @click="addToReply(plainText)"
        >Add to reply</button>
        <button v-if="publicUrl" type="button" class="action" :disabled="!canAdd" @click="addLink">Add link</button>
        <button type="button" class="action" :class="{ wide: !publicUrl }" :disabled="!plainText" @click="copy(plainText)">
          {{ copied ? 'Copied' : 'Copy text' }}
        </button>
      </div>
      <p v-if="!canAdd" class="note">Take over the chat to add it to your reply.</p>
      <span class="sr-only" aria-live="polite">{{ copied ? 'Copied to the clipboard' : '' }}</span>
    </template>
  </div>
</template>

<style scoped>
.hc-article {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.back,
.link {
  align-self: flex-start;
  padding: 2px 0;
  border: 0;
  background: none;
  color: var(--text2);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.link {
  color: var(--accent-ink);
}

.back:hover {
  color: var(--text);
}

.title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.35;
  color: var(--text);
  overflow-wrap: anywhere;
}

.title:focus {
  outline: 0;
}

.title:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: 2px;
}

.meta,
.note {
  margin: 0;
  font-size: 12px;
  color: var(--muted);
}

.note.error {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  color: var(--c-coral);
}

.body {
  padding: 10px 12px;
  border: 1px solid var(--o08);
  border-radius: 10px;
  background: var(--surface);
}

/* Add to reply on its own row; Add link and Copy text share the next one (Copy text alone when there is no link) */
.actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.action.primary,
.action.wide {
  grid-column: 1 / -1;
}

.action {
  min-width: 0;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--o12);
  border-radius: 8px;
  background: var(--surface);
  color: var(--text2);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.action.primary {
  border-color: transparent;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
}

.action:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.back:focus-visible,
.link:focus-visible,
.action:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: 2px;
}
</style>
