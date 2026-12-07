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

<script setup lang="ts" name="SendProblemGuide">
import type { SendProblemAdvice } from '@/services/channels'

/**
 * Why Meta won't let a WhatsApp number send, and the steps to fix it in the
 * business's own Meta account. The words all come from the backend's advice,
 * so this reads the same in the Manage dialog, the inbox and the email.
 */
defineProps<{
  advice: SendProblemAdvice
  /** Offer the Reconnect button when the fix ends with one */
  canReconnect?: boolean
}>()

const emit = defineEmits<{ (e: 'reconnect'): void }>()
</script>

<template>
  <section class="spg" role="status" :aria-label="advice.title" :data-code="advice.code ?? ''">
    <p class="spg-title">
      <font-awesome-icon icon="fa-solid fa-triangle-exclamation" class="spg-icon" aria-hidden="true" />
      {{ advice.title }}
    </p>
    <p class="spg-owner">{{ advice.meta_side }}</p>
    <ol class="spg-steps">
      <li v-for="step in advice.steps" :key="step">{{ step }}</li>
    </ol>
    <ul v-if="advice.notes.length" class="spg-notes">
      <li v-for="note in advice.notes" :key="note">{{ note }}</li>
    </ul>
    <p class="spg-meta">Meta says: “{{ advice.meta_message }}”</p>
    <div class="spg-actions">
      <button
        v-if="canReconnect && advice.reconnect"
        type="button"
        class="spg-btn spg-btn-primary"
        @click="emit('reconnect')"
      >
        Reconnect
      </button>
      <a
        :href="advice.action_url"
        target="_blank"
        rel="noopener noreferrer"
        class="spg-btn"
        :class="{ 'spg-btn-primary': !(canReconnect && advice.reconnect) }"
      >
        {{ advice.action_label }}
        <font-awesome-icon icon="fa-solid fa-arrow-up-right-from-square" class="spg-ext" aria-hidden="true" />
      </a>
      <a :href="advice.help_url" target="_blank" rel="noopener noreferrer" class="spg-link">Full guide</a>
    </div>
  </section>
</template>

<style scoped>
.spg {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
  background: var(--warning-bg);
  border: 1px solid var(--warning-border);
  border-radius: var(--radius-md);
  color: var(--text);
  font-size: 13.5px;
  line-height: 1.5;
}

.spg p {
  margin: 0;
}

.spg-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-weight: var(--font-weight-semibold);
  font-size: 14px;
}

.spg-icon {
  color: var(--warning);
  flex-shrink: 0;
}

.spg-owner {
  font-weight: var(--font-weight-medium);
}

.spg-steps,
.spg-notes {
  margin: 0;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.spg-notes {
  color: var(--text2);
  font-size: 12.5px;
}

.spg-meta {
  color: var(--text3);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.spg-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-top: 2px;
}

.spg-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-btn);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-sans);
  text-decoration: none;
  cursor: pointer;
  transition: var(--transition-fast);
}

.spg-btn-primary {
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border-color: transparent;
}

.spg-ext {
  font-size: 11px;
}

.spg-link {
  color: var(--accent-ink);
  font-weight: 600;
  font-size: 13px;
}
</style>
