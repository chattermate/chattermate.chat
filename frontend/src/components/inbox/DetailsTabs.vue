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
 * The details panel's tab bar (Details, Help center). A tab list in the WAI
 * pattern: one tab in the Tab order, arrows / Home / End move and choose.
 * It stays at the top of the panel while the panel scrolls.
 */
import { nextTick, ref } from 'vue'
import { DETAILS_TABS, detailsPanelId, detailsTabId } from './detailsTabs'
import type { DetailsTab } from './inboxHelpCenter'

const selected = defineModel<DetailsTab>({ required: true })
const buttons = ref<HTMLButtonElement[]>([])

const STEP: Record<string, (index: number, count: number) => number> = {
  ArrowRight: (i, n) => (i + 1) % n,
  ArrowLeft: (i, n) => (i - 1 + n) % n,
  Home: () => 0,
  End: (_, n) => n - 1,
}

async function onKeydown(event: KeyboardEvent) {
  const step = STEP[event.key]
  if (!step) return
  event.preventDefault()
  const index = DETAILS_TABS.findIndex((tab) => tab.id === selected.value)
  const next = step(Math.max(index, 0), DETAILS_TABS.length)
  selected.value = DETAILS_TABS[next].id
  await nextTick()
  buttons.value[next]?.focus()
}
</script>

<template>
  <div class="details-tabs" role="tablist" aria-label="Details panel" @keydown="onKeydown">
    <button
      v-for="tab in DETAILS_TABS"
      :id="detailsTabId(tab.id)"
      :key="tab.id"
      ref="buttons"
      type="button"
      role="tab"
      class="details-tab"
      :aria-selected="tab.id === selected"
      :aria-controls="detailsPanelId(tab.id)"
      :tabindex="tab.id === selected ? 0 : -1"
      @click="selected = tab.id"
    >{{ tab.label }}</button>
  </div>
</template>

<style scoped>
.details-tabs {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  gap: 4px;
  padding: 0 12px;
  background: var(--bg2);
  border-bottom: 1px solid var(--o07);
}

.details-tab {
  flex: 1;
  height: 40px;
  padding: 0 8px;
  border: 0;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  background: none;
  color: var(--muted);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.details-tab:hover {
  color: var(--text);
}

.details-tab[aria-selected='true'] {
  color: var(--text);
  border-bottom-color: var(--accent-solid);
}

.details-tab:focus-visible {
  outline: 2px solid var(--accent-border);
  outline-offset: -2px;
  border-radius: 6px;
}
</style>
