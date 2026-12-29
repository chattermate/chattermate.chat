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
import { computed } from 'vue'
import { channelGlyph } from '@/utils/channelGlyphs'

/** Where an agent answers: the website chat every agent has, then the channels it's connected to. */
const props = withDefaults(defineProps<{ channels?: string[] }>(), { channels: () => [] })

const badges = computed(() => ['web', ...props.channels].map((id) => ({ id, ...channelGlyph(id) })))
</script>

<template>
  <span v-for="badge in badges" :key="badge.id" class="agent-channel" :data-channel="badge.id">
    <span class="agent-channel__glyph" :style="{ background: badge.color }" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="9" height="9" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path :d="badge.path" /></svg>
    </span>
    {{ badge.label }}
  </span>
</template>

<style scoped>
.agent-channel {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px 4px 5px;
  border: 1px solid var(--o12);
  border-radius: 999px;
  background: var(--o07);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.agent-channel__glyph {
  flex: none;
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  color: #fff;
}
</style>
