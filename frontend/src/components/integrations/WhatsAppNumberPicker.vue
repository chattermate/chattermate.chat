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

<!--
  A WhatsApp signup can reach several numbers (a phone names none, or the
  customer's accounts hold more than one): the customer chooses which one.
  Numbers that can't be chosen are shown, with why, so none seems missing.
-->
<script setup lang="ts">
import { ref } from 'vue'
import type { WhatsAppNumberOption, WhatsAppNumberState } from '@/services/channels'

defineProps<{
  numbers: WhatsAppNumberOption[]
  connecting: boolean
}>()

const emit = defineEmits<{
  (e: 'select', phoneNumberId: string): void
}>()

const NOTES: Record<WhatsAppNumberState, string> = {
  ready: '',
  connected: 'Already connected here. Choosing it reconnects it.',
  elsewhere: 'Connected to another ChatterMate workspace',
  not_verified: 'Not verified with Meta yet',
}

const choosable = (option: WhatsAppNumberOption) => option.status === 'ready' || option.status === 'connected'

// Which row is being connected, so only it shows a spinner (and the rest lock)
const pendingId = ref('')

const choose = (option: WhatsAppNumberOption) => {
  pendingId.value = option.id
  emit('select', option.id)
}
</script>

<template>
  <div class="picker" data-testid="whatsapp-number-picker">
    <p class="picker-intro">Which number should ChatterMate answer?</p>
    <ul class="picker-list">
      <li v-for="option in numbers" :key="option.id">
        <button
          type="button"
          class="picker-row"
          :disabled="connecting || !choosable(option)"
          @click="choose(option)"
        >
          <span class="picker-text">
            <!-- Numbers read left to right in every language; names go their own way -->
            <span class="picker-number" dir="ltr">{{ option.number }}</span>
            <span v-if="option.name || option.account" class="picker-name" dir="auto">
              {{ [option.name, option.account].filter(Boolean).join(' · ') }}
            </span>
            <span v-if="NOTES[option.status]" class="picker-note">{{ NOTES[option.status] }}</span>
            <span v-if="option.name_in_review" class="picker-note">Meta is still reviewing its display name</span>
          </span>
          <font-awesome-icon
            v-if="connecting && pendingId === option.id"
            icon="fa-solid fa-spinner"
            spin
          />
          <font-awesome-icon v-else-if="choosable(option)" icon="fa-solid fa-chevron-right" class="picker-chevron" />
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.picker {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.picker-intro {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
}

.picker-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.picker-row {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-btn, 8px);
  background: var(--background-soft);
  color: inherit;
  font-size: 14px;
  cursor: pointer;
  text-align: start;
}

.picker-row:hover:not(:disabled) {
  border-color: var(--accent-solid);
}

.picker-row:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.picker-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.picker-number {
  font-weight: 600;
  unicode-bidi: isolate;
}

.picker-name,
.picker-note {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-name {
  color: var(--text-color);
  unicode-bidi: plaintext;
}

.picker-note {
  color: var(--muted);
  font-size: 12px;
}

.picker-chevron {
  color: var(--muted);
  flex-shrink: 0;
}
</style>
