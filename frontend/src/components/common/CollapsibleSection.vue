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
import { ref, useId } from 'vue'

// Optional fields behind a one-line toggle. They stay mounted while hidden, so
// what was entered is kept.
const props = defineProps<{ label: string; hint?: string; startOpen?: boolean }>()

const open = ref(props.startOpen)
const bodyId = useId()
</script>

<template>
  <section class="collapsible">
    <button type="button" class="collapsible-toggle" :aria-expanded="open" :aria-controls="bodyId" @click="open = !open">
      <font-awesome-icon icon="fa-solid fa-chevron-right" class="collapsible-chevron" :class="{ open }" aria-hidden="true" />
      <span class="collapsible-label">{{ label }}</span>
      <span v-if="hint" class="collapsible-hint">{{ hint }}</span>
    </button>
    <div v-show="open" :id="bodyId" class="collapsible-body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.collapsible-toggle {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  width: 100%;
  min-height: 44px;
  padding: 0;
  background: none;
  border: none;
  border-radius: var(--radius-input);
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}

.collapsible-toggle:focus-visible {
  outline: 2px solid var(--accent-ink);
  outline-offset: 2px;
}

.collapsible-label {
  font-weight: 600;
}

.collapsible-hint {
  font-size: 13px;
  color: var(--muted);
}

.collapsible-chevron {
  font-size: 11px;
  color: var(--muted);
  transition: transform var(--transition-fast);
}

.collapsible-chevron.open {
  transform: rotate(90deg);
}

.collapsible-body {
  padding-top: 14px;
}

@media (prefers-reduced-motion: reduce) {
  .collapsible-chevron {
    transition: none;
  }
}
</style>
