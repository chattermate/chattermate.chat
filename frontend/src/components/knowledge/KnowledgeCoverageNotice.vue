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
// Rows shown at once; the rest come up as these are linked
const MAX_ROWS = 5

const onlyAgent = computed(() => (props.agents.length === 1 ? props.agents[0] : null))

// With no agent yet, the first one created answers from all of them.
// With one agent every source goes to it, so one sentence and one button do.
// With several, each source gets its own row and its own choice of agent.
const sourceText = computed(() => {
  const n = props.unlinked.length
  if (!props.agents.length) {
    return n === 1
      ? 'No agent answers from this source yet, because you have no agent. Your first agent will.'
      : 'No agent answers from these sources yet, because you have no agent. Your first agent will answer from all of them.'
  }
  if (!onlyAgent.value) {
    return n === 1
      ? 'This source isn’t linked to an agent, so no agent answers from it. Choose who should:'
      : `${n} sources aren’t linked to an agent, so no agent answers from them. Choose who answers from each:`
  }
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

const rows = computed(() => props.unlinked.slice(0, MAX_ROWS))
const hiddenRows = computed(() => Math.max(0, props.unlinked.length - MAX_ROWS))

// Each row's chosen agent. An agent with nothing to answer from is the likely
// pick, so when there is exactly one it starts chosen.
const choices = ref<Record<number, string>>({})
watch(
  () => [props.unlinked.map((s) => s.id).join(), props.bareAgents.map((a) => a.id).join(), props.agents.length],
  () => {
    const suggested = props.bareAgents.length === 1 ? props.bareAgents[0].id : ''
    const next: Record<number, string> = {}
    for (const source of props.unlinked) {
      const kept = choices.value[source.id]
      next[source.id] = kept && props.agents.some((a) => a.id === kept) ? kept : suggested
    }
    choices.value = next
  },
  { immediate: true },
)

// The row whose link is running, for its "Linking…" label
const pendingId = ref<number | null>(null)
watch(
  () => props.linking,
  (busy) => {
    if (!busy) pendingId.value = null
  },
)

function linkAll() {
  if (!onlyAgent.value || props.linking) return
  emit('link', onlyAgent.value.id, props.unlinked.map((s) => s.id))
}

function linkOne(sourceId: number) {
  const agentId = choices.value[sourceId]
  if (!agentId || props.linking) return
  pendingId.value = sourceId
  emit('link', agentId, [sourceId])
}

const agentKnowledgeTab = (id: string) => ({ path: '/ai-agents', query: { agent: id, tab: 'knowledge' } })
</script>

<template>
  <div v-if="unlinked.length || bareAgents.length" class="coverage" role="status">
    <div class="coverage__text">
      <p v-if="bareAgents.length" class="coverage__line">{{ agentText }}</p>
      <p v-if="unlinked.length" class="coverage__line">{{ sourceText }}</p>
    </div>

    <div v-if="unlinked.length && onlyAgent" class="coverage__actions">
      <button class="coverage__btn" type="button" :disabled="linking" @click="linkAll">
        {{ linking ? 'Linking…' : `Link to ${onlyAgent.name}` }}
      </button>
    </div>
    <div v-else-if="unlinked.length && !agents.length" class="coverage__actions">
      <router-link class="coverage__btn" to="/ai-agents">Create an agent</router-link>
    </div>
    <ul v-else-if="unlinked.length" class="coverage__rows">
      <li v-for="source in rows" :key="source.id" class="coverage__row">
        <span class="coverage__source" :title="source.label">{{ source.label }}</span>
        <label class="sr-only" :for="`kb-coverage-agent-${source.id}`">Agent to answer from {{ source.label }}</label>
        <select :id="`kb-coverage-agent-${source.id}`" v-model="choices[source.id]" class="coverage__select"
          :disabled="linking">
          <option value="" disabled>Choose an agent</option>
          <option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agent.name }}</option>
        </select>
        <button class="coverage__btn" type="button" :disabled="linking || !choices[source.id]"
          @click="linkOne(source.id)">
          {{ linking && pendingId === source.id ? 'Linking…' : 'Link' }}
        </button>
      </li>
      <li v-if="hiddenRows" class="coverage__more">
        {{ hiddenRows }} more after these.
      </li>
    </ul>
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

.coverage__rows {
  flex-basis: 100%;
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.coverage__row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.coverage__source {
  flex: 1 1 200px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}

.coverage__more {
  color: var(--muted);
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
