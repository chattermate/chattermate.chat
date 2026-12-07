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

<!-- Shown in a channel's dialog when the chosen agent has nothing to answer
     from. Quiet while a crawl for the agent is still on its way. The link opens
     a new tab: leaving the dialog would leave the channel with no agent. -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { knowledgeService } from '@/services/knowledge'

const props = defineProps<{ agentId: string }>()

const bare = ref(false)
const router = useRouter()
const knowledgeHref = computed(
  () => router.resolve({ path: '/ai-agents', query: { agent: props.agentId, tab: 'knowledge' } }).href,
)

const inFlight = (item: { status?: string }) => item.status === 'pending' || item.status === 'processing'

async function check(agentId: string) {
  bare.value = false
  if (!agentId) return
  try {
    const [page, queue] = await Promise.all([
      knowledgeService.getKnowledgeByAgent(agentId, 1, 1),
      knowledgeService.getAgentQueueItems(agentId),
    ])
    if (agentId !== props.agentId) return
    const sources = page?.pagination?.total ?? page?.knowledge?.length ?? 0
    const learning = (queue?.queue_items || []).some(inFlight)
    bare.value = sources === 0 && !learning
  } catch (err) {
    // Advisory only: the channel still connects without it.
    console.error('Failed to check the agent’s knowledge:', err)
  }
}

watch(() => props.agentId, check, { immediate: true })
</script>

<template>
  <p v-if="bare" class="agent-knowledge-notice" role="status" data-testid="agent-knowledge-notice">
    This agent has no knowledge yet, so it can only give general answers.
    <a :href="knowledgeHref" target="_blank" rel="noopener">Add knowledge</a>
  </p>
</template>

<style scoped>
.agent-knowledge-notice {
  margin: 8px 0 16px;
  padding: 10px 12px;
  border: 1px solid var(--warning-border);
  border-radius: var(--radius-md, 8px);
  background: var(--warning-bg);
  color: var(--text);
  font-size: 14px;
  line-height: 1.5;
}

.agent-knowledge-notice a {
  color: inherit;
  font-weight: 600;
  text-decoration: underline;
}
</style>
