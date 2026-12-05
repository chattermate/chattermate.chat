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
import { onMounted, ref, watch } from 'vue'
import { knowledgeService } from '@/services/knowledge'
import type { QueueItem } from '@/types/knowledge'

/**
 * Shown on every tab of an agent but Knowledge (which has its own banner)
 * while the agent has no knowledge linked: it is answering customers from
 * nothing, and the owner may never open that tab. Checked again on each tab
 * change, so linking a source clears it.
 */
const props = defineProps<{
  agentId: string
  // Changes whenever the shown tab does
  tab: string
}>()

defineEmits<{ (e: 'open-knowledge'): void }>()

const bare = ref(false)
// Quick tab switches overlap checks: only the latest may set the answer
let latest = 0

async function check() {
  const run = ++latest
  try {
    const [page, queue] = await Promise.all([
      knowledgeService.getKnowledgeByAgent(props.agentId, 1, 1),
      knowledgeService.getAgentQueueItems(props.agentId),
    ])
    const total = page?.pagination?.total ?? page?.knowledge?.length ?? 0
    const crawling = ((queue?.queue_items || []) as QueueItem[]).some(
      (q) => q.status === 'pending' || q.status === 'processing',
    )
    if (run === latest) bare.value = total === 0 && !crawling
  } catch (err) {
    // Advisory only: say nothing rather than something wrong
    console.error('Failed to check agent knowledge:', err)
    if (run === latest) bare.value = false
  }
}

onMounted(check)
watch(() => props.tab, check)
</script>

<template>
  <div v-if="bare && tab !== 'knowledge'" class="no-kb" role="status">
    <span>This agent has no knowledge linked, so it can only give general answers.</span>
    <button class="no-kb__action" type="button" @click="$emit('open-knowledge')">Add knowledge</button>
  </div>
</template>

<style scoped>
.no-kb {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 11px 14px;
  margin-bottom: 16px;
  background: var(--warning-bg);
  border: 1px solid var(--warning-border);
  border-radius: 11px;
  color: var(--text);
  font-size: 13.5px;
  line-height: 1.5;
}

.no-kb__action {
  flex-shrink: 0;
  padding: 7px 13px;
  border-radius: 9px;
  border: 1px solid var(--o14);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-sans);
  cursor: pointer;
}

.no-kb__action:hover {
  border-color: var(--accent-ink);
}
</style>
