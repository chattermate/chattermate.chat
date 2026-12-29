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
 * Who gets a handed-over chat while none of the chosen groups can: with no
 * group chosen, or nobody active in them, it goes to everyone who can answer
 * unassigned chats (the backend's services/handover_team.py). Shows nothing
 * otherwise.
 */
import { computed, onMounted, ref } from 'vue'
import InitialsStack from '@/components/agent/InitialsStack.vue'
import { agentService } from '@/services/agent'
import type { UserGroup } from '@/types/user'
import { hasActiveMember } from '@/utils/groupMembers'
import { joinNames } from '@/utils/knowledgeCoverage'

/** Past this many, the rest are counted instead of named. */
const NAMES_SHOWN = 3

const props = defineProps<{
  groups: Pick<UserGroup, 'id' | 'users'>[]
  selectedIds: string[]
}>()

const names = ref<string[]>([])

// A group we have no member list for counts as staffed: better no note than a wrong one
const staffed = computed(() => props.selectedIds.some((id) => {
  const group = props.groups.find((candidate) => candidate.id === id)
  return !group || hasActiveMember(group)
}))

const people = computed(() => {
  const rest = names.value.length - NAMES_SHOWN
  return joinNames(rest > 0 ? [...names.value.slice(0, NAMES_SHOWN), `${rest} more`] : names.value)
})

const why = computed(() => {
  const reason = props.selectedIds.length ? 'Nobody is active in the groups you chose' : 'No group chosen'
  if (!names.value.length) return `${reason}.`
  return `${reason}, so ${people.value} ${names.value.length === 1 ? 'gets' : 'get'} them.`
})

onMounted(async () => {
  try {
    names.value = await agentService.getHandoverFallback()
  } catch (error) {
    console.error('Could not load who gets handed-over chats:', error)
  }
})
</script>

<template>
  <div v-if="!staffed" class="handover-fallback" role="status">
    <InitialsStack :names="names" />
    <div class="handover-fallback__text">
      <p class="handover-fallback__who">Chats go to everyone who can answer them</p>
      <p class="handover-fallback__why">{{ why }}</p>
    </div>
  </div>
</template>

<style scoped>
.handover-fallback {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-sm) 12px;
  padding: 12px var(--space-md);
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-input);
  background: var(--accent-bg-06);
  font-size: var(--text-sm);
  line-height: 1.5;
}

/* On a phone the words take the full width, under the initials */
.handover-fallback__text {
  flex: 1 1 240px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.handover-fallback__text p {
  margin: 0;
}

.handover-fallback__who {
  color: var(--text-color);
  font-weight: 500;
}

.handover-fallback__why {
  color: var(--text-muted);
}
</style>
