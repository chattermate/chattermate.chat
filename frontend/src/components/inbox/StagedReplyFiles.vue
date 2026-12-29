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
/** The files that will go with the reply, with how far a large one's upload is. */
import type { StagedFile } from '@/composables/useStagedFiles'
import { isImageType } from '@/utils/chatFiles'

defineProps<{
  files: StagedFile[]
  fileSize: (bytes: number) => string
}>()

defineEmits<{ (e: 'remove', index: number): void }>()
</script>

<template>
  <ul v-if="files.length" class="staged" aria-label="Files to send">
    <li v-for="(file, index) in files" :key="index" class="file">
      <img v-if="isImageType(file.type)" :src="file.url" alt="" class="thumb" />
      <span v-else class="thumb" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" /><path d="M13 2v7h7" /></svg>
      </span>
      <span class="info">
        <span class="name">{{ file.filename }}</span>
        <progress
          v-if="file.progress !== undefined"
          class="progress"
          max="1"
          :value="file.progress"
          :aria-label="`Uploading ${file.filename}`"
        ></progress>
        <span v-else class="size">{{ fileSize(file.size) }}</span>
      </span>
      <button type="button" class="remove" :aria-label="`Remove ${file.filename}`" @click="$emit('remove', index)">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
      </button>
    </li>
  </ul>
</template>

<style scoped>
.staged {
  list-style: none;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 4px 12px;
}

.file {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
  padding: 4px;
  border-radius: 8px;
  background: var(--o05);
}

.thumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 6px;
  background: var(--surface);
  color: var(--muted);
  object-fit: cover;
}

.info {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.name {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--text);
}

.size {
  font-size: 12px;
  color: var(--muted);
}

.progress {
  width: 120px;
  height: 6px;
  margin: 5px 0;
  accent-color: var(--accent-ink);
}

.remove {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: none;
  color: var(--muted);
  cursor: pointer;
}

.remove:hover {
  background: var(--o08);
  color: var(--text);
}

.remove:focus-visible {
  outline: 2px solid var(--accent-border);
}
</style>
