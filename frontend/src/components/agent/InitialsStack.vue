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
/** People as overlapping initials, the first few drawn and the rest counted.
 * Decoration: the names are always written next to it. */
import { computed } from 'vue'
import { getInitials } from '@/utils/text'

const props = withDefaults(defineProps<{ names: string[]; max?: number }>(), { max: 3 })

const shown = computed(() => props.names.slice(0, props.max))
const rest = computed(() => props.names.length - shown.value.length)
</script>

<template>
  <span v-if="names.length" class="initials-stack" aria-hidden="true">
    <span v-for="(name, i) in shown" :key="i" class="initials" :title="name">{{ getInitials(name) }}</span>
    <span v-if="rest > 0" class="initials initials--rest">+{{ rest }}</span>
  </span>
</template>

<style scoped>
.initials-stack {
  display: inline-flex;
  flex-shrink: 0;
}

.initials {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 28px;
  padding: 0 var(--space-xs);
  border: 2px solid var(--surface);
  border-radius: var(--radius-pill);
  background: color-mix(in srgb, var(--accent-ink) 16%, var(--surface));
  color: var(--accent-ink);
  font-size: 0.625rem;
  font-weight: 600;
  line-height: 1;
}

.initials + .initials {
  margin-left: -5px;
}

.initials--rest {
  background: color-mix(in srgb, var(--text-color) 8%, var(--surface));
  color: var(--text-muted);
}
</style>
