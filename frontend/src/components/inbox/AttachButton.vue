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
/** Picks files for the reply; more than one at a time. */
import { ref } from 'vue'
import { acceptChatFiles, type AddedFileKind } from '@/utils/chatFiles'

defineProps<{
  /** What this chat takes besides the usual files */
  addedKinds?: AddedFileKind[]
}>()

const emit = defineEmits<{ (e: 'pick', files: File[]): void }>()

const input = ref<HTMLInputElement | null>(null)

function onChange(event: Event) {
  const target = event.target as HTMLInputElement
  const picked = Array.from(target.files ?? [])
  // Reset at once, so the same file can be picked again
  target.value = ''
  emit('pick', picked)
}
</script>

<template>
  <input
    ref="input"
    type="file"
    class="picker"
    :accept="acceptChatFiles(addedKinds)"
    multiple
    tabindex="-1"
    aria-hidden="true"
    @change="onChange"
  />
  <button
    type="button"
    class="attach"
    aria-label="Attach files"
    title="Attach files (or paste a screenshot)"
    @click="input?.click()"
  >
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
  </button>
</template>

<style scoped>
.picker {
  display: none;
}

.attach {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: none;
  color: var(--muted);
  cursor: pointer;
}

.attach:hover {
  background: var(--o05);
  color: var(--text);
}

.attach:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: 1px;
}
</style>
