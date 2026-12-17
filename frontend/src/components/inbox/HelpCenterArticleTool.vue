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
 * The reply box's help center button: opens ArticlePicker, and adds the picked
 * article to the reply at the caret (its link while the help center is public,
 * its answer as text while it is team-only). Shown only when the help center
 * has published articles. A click outside, or Escape, closes the picker.
 */
import { inject, onBeforeUnmount, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { navIconSvg } from '@/components/layout/navIcons'
import { useHelpCenterArticlesAvailable } from '@/composables/useHelpCenterArticlesAvailable'
import { helpCenterReaderService } from '@/services/helpCenterReader'
import type { ReaderArticleSummary } from '@/types/helpCenterReader'
import { apiErrorMessage } from '@/utils/apiError'
import { articleReplyText } from '@/utils/articleText'
import ArticlePicker from './ArticlePicker.vue'
import { COMPOSER_HANDLE, insertIntoReply } from './composerHandle'

defineProps<{ disabled: boolean }>()

const composer = inject(COMPOSER_HANDLE)!
const { available } = useHelpCenterArticlesAvailable()
const root = ref<HTMLElement | null>(null)
const open = ref(false)
const busySlug = ref<string | null>(null)
let unmounted = false

function close() {
  open.value = false
  composer.input.value?.focus()
}

async function pick(article: ReaderArticleSummary) {
  if (busySlug.value) return
  busySlug.value = article.slug
  try {
    const full = await helpCenterReaderService.getArticle(article.slug)
    // The chat was left (or the box closed) while it loaded: nowhere to add it
    if (unmounted || !open.value) return
    open.value = false
    await insertIntoReply(composer, articleReplyText(full))
  } catch (failure) {
    if (!unmounted) toast.error(apiErrorMessage(failure, 'Could not add the article. Please try again.'))
  } finally {
    busySlug.value = null
  }
}

function onPointerDown(event: PointerEvent) {
  if (root.value && !root.value.contains(event.target as Node)) open.value = false
}

watch(open, (isOpen) => {
  if (isOpen) document.addEventListener('pointerdown', onPointerDown)
  else document.removeEventListener('pointerdown', onPointerDown)
})

onBeforeUnmount(() => {
  unmounted = true
  document.removeEventListener('pointerdown', onPointerDown)
})
</script>

<template>
  <span v-if="available" ref="root" class="help-article-tool">
    <button
      type="button"
      class="tool"
      aria-label="Add a help center article"
      aria-haspopup="dialog"
      :aria-expanded="open"
      title="Add a help center article"
      :disabled="disabled"
      @click="open = !open"
    >
      <span aria-hidden="true" v-html="navIconSvg('helpcenter', 16)"></span>
    </button>
    <ArticlePicker v-if="open" :busy-slug="busySlug" @pick="pick" @close="close" />
  </span>
</template>

<style scoped>
/* No box of its own: the button sits in the tool row, the picker opens above the composer */
.help-article-tool {
  display: contents;
}
</style>
