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
import { computed, ref, watch } from 'vue'
import type { KnowledgeLinkedAgent } from '@/types/knowledge'
import { joinNames } from '@/utils/knowledgeCoverage'

/**
 * The organization Knowledge page's warning while a source reaches no agent or
 * an agent has nothing to answer from. It stays until that is fixed: it has no
 * dismiss, because an agent without knowledge keeps answering customers.
 */
const props = defineProps<{
  // Sources linked to no agent
  unlinked: Array<{ id: number; label: string }>
  // Every agent in the organization
  agents: KnowledgeLinkedAgent[]
  // Agents linked to no source
  bareAgents: KnowledgeLinkedAgent[]
  linking: boolean
}>()

const emit = defineEmits<{ (e: 'link', agentId: string, knowledgeIds: number[]): void }>()

const MAX_NAMED = 3

const sourceText = computed(() => {
  const n = props.unlinked.length
  const names = props.unlinked.slice(0, MAX_NAMED).map((s) => `“${s.label}”`)
  if (n > MAX_NAMED) names.push(`${n - MAX_NAMED} more`)
  return n === 1
    ? `${names[0]} isn’t linked to an agent, so no agent answers from it.`
    : `${joinNames(names)} aren’t linked to an agent, so no agent answers from them.`
})

const agentText = computed(() => {
  const names = props.bareAgents.map((a) => a.name)
  return names.length === 1
    ? `${names[0]} has no knowledge, so it can only give general answers.`
    : `${joinNames(names)} have no knowledge, so they can only give general answers.`
})

// With one agent, linking needs no choice. With several, an agent with nothing
// to answer from is the likely one to pick.
const onlyAgent = computed(() => (props.agents.length === 1 ? props.agents[0] : null))
const choice = ref('')
watch(
  () => props.bareAgents.map((a) => a.id).join(),
  () => {
    if (!props.agents.some((a) => a.id === choice.value)) choice.value = ''
    if (!choice.value && props.bareAgents.length === 1) choice.value = props.bareAgents[0].id
  },
  { immediate: true },
)

function link() {
  const agentId = onlyAgent.value?.id ?? choice.value
  if (!agentId || props.linking) return
  emit('link', agentId, props.unlinked.map((s) => s.id))
}

const agentKnowledgeTab = (id: string) => ({ path: '/ai-agents', query: { agent: id, tab: 'knowledge' } })
</script>

<template>
  <div v-if="unlinked.length || bareAgents.length" class="coverage" role="status">
    <div class="coverage__text">
      <p v-if="bareAgents.length" class="coverage__line">{{ agentText }}</p>
      <p v-if="unlinked.length" class="coverage__line">{{ sourceText }}</p>
    </div>

    <div v-if="unlinked.length" class="coverage__actions">
      <button v-if="onlyAgent" class="coverage__btn" type="button" :disabled="linking" @click="link">
        {{ linking ? 'Linking…' : `Link to ${onlyAgent.name}` }}
      </button>
      <template v-else>
        <label class="sr-only" for="kb-coverage-agent">Agent to link to</label>
        <select id="kb-coverage-agent" v-model="choice" class="coverage__select" :disabled="linking">
          <option value="" disabled>Choose an agent</option>
          <option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agent.name }}</option>
        </select>
        <button class="coverage__btn" type="button" :disabled="linking || !choice" @click="link">
          {{ linking ? 'Linking…' : 'Link' }}
        </button>
      </template>
    </div>
    <div v-else class="coverage__actions">
      <router-link v-for="agent in bareAgents.slice(0, MAX_NAMED)" :key="agent.id" class="coverage__btn"
        :to="agentKnowledgeTab(agent.id)">
        Add knowledge to {{ agent.name }}
      </router-link>
    </div>
  </div>
</template>

<style scoped>
.coverage {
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

.coverage__text {
  min-width: 0;
  flex: 1 1 280px;
}

.coverage__line {
  margin: 0;
}

.coverage__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.coverage__select {
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid var(--o14);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-family: var(--font-sans);
}

.coverage__btn {
  flex-shrink: 0;
  padding: 7px 13px;
  border-radius: 9px;
  border: 1px solid var(--o14);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-sans);
  text-decoration: none;
  cursor: pointer;
}

.coverage__btn:hover:not(:disabled) {
  border-color: var(--accent-ink);
}

.coverage__btn:disabled {
  opacity: 0.6;
  cursor: default;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
