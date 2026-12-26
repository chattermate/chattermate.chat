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
/** The groups an agent hands its chats to, and who gets them while none can. */
import { computed } from 'vue'
import HandoverFallbackNote from '@/components/agent/HandoverFallbackNote.vue'
import InitialsStack from '@/components/agent/InitialsStack.vue'
import type { UserGroup } from '@/types/user'
import { activeMembers } from '@/utils/groupMembers'

const props = defineProps<{
  groups: UserGroup[]
  loading: boolean
  disabled: boolean
}>()

const selectedIds = defineModel<string[]>({ required: true })

const cards = computed(() => props.groups.map((group) => {
  const members = activeMembers(group)
  return {
    id: group.id,
    name: group.name,
    members: (members ?? []).map((user) => user.full_name || user.email),
    size: members && (members.length === 1 ? '1 person' : members.length ? `${members.length} people` : 'Nobody active'),
  }
}))
</script>

<template>
  <div class="transfer-groups">
    <span id="transfer-groups-label" class="transfer-groups__title">Transfer Groups</span>
    <p class="transfer-groups__hint">Choose who gets the chats that need a person.</p>

    <p v-if="loading" class="transfer-groups__hint">Loading groups...</p>
    <div v-else class="transfer-groups__body">
      <HandoverFallbackNote :groups="groups" :selected-ids="selectedIds" />

      <div v-if="cards.length" class="group-cards" role="group" aria-labelledby="transfer-groups-label">
        <label
          v-for="card in cards"
          :key="card.id"
          class="group-card"
          :class="{ 'group-card--on': selectedIds.includes(card.id), 'group-card--disabled': disabled }"
        >
          <input v-model="selectedIds" type="checkbox" :value="card.id" :disabled="disabled">
          <span class="group-card__text">
            <span class="group-card__name">{{ card.name }}</span>
            <span v-if="card.size" class="group-card__size">{{ card.size }}</span>
          </span>
          <InitialsStack :names="card.members" />
        </label>
      </div>
      <router-link v-else to="/human-agents" class="transfer-groups__create">
        Create a group <font-awesome-icon icon="fa-solid fa-arrow-right" />
      </router-link>
    </div>
  </div>
</template>

<style scoped>
.transfer-groups__title {
  display: block;
  color: var(--text-color);
  font-size: var(--text-sm);
  font-weight: 500;
  line-height: 1.4;
}

.transfer-groups__hint {
  margin: var(--space-xs) 0 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.transfer-groups__body {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.group-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr));
  gap: var(--space-sm);
}

.group-card {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-input);
  background: var(--surface);
  cursor: pointer;
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.group-card:hover {
  border-color: var(--border-color-hover);
}

.group-card--on,
.group-card--on:hover {
  border-color: var(--accent-ink);
  background: var(--accent-bg-06);
}

.group-card--disabled {
  cursor: default;
}

.group-card:has(:focus-visible) {
  outline: 2px solid var(--accent-ink);
  outline-offset: 2px;
}

.group-card input {
  /* Drawn here: the browser's own box is bright white on the dark theme */
  appearance: none;
  display: grid;
  place-content: center;
  flex-shrink: 0;
  width: 18px;
  height: 18px;
  margin: 0;
  border: 1.5px solid var(--text-muted);
  border-radius: 5px;
  outline: none;
  cursor: inherit;
}

.group-card input:checked {
  border-color: var(--accent-ink);
  background: var(--accent-ink);
}

.group-card input:checked::before {
  content: '';
  width: 5px;
  height: 9px;
  margin-top: -2px;
  border: solid var(--surface);
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}

.group-card--disabled input {
  opacity: 0.6;
}

.group-card__text {
  flex: 1;
  min-width: 0;
}

.group-card__name,
.group-card__size {
  display: block;
  line-height: 1.4;
}

.group-card__name {
  overflow-wrap: anywhere;
  color: var(--text-color);
  font-size: var(--text-sm);
  font-weight: 500;
}

.group-card__size {
  color: var(--text-muted);
  font-size: var(--text-xs);
}

.transfer-groups__create {
  display: inline-flex;
  align-items: center;
  gap: var(--space-sm);
  color: var(--primary-color);
  font-size: var(--text-sm);
  font-weight: 500;
  text-decoration: none;
}

@media (prefers-reduced-motion: reduce) {
  .group-card {
    transition: none;
  }
}
</style>
