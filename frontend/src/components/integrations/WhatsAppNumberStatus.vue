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

<script setup lang="ts" name="WhatsAppNumberStatus">
import { computed } from 'vue'
import type { NumberStatus } from '@/services/channels'

/**
 * What a connected WhatsApp number can actually do, from the fields Meta
 * keeps on it (backend whatsapp_number_status): a test number that only
 * reaches the numbers added in Meta, a display name in review, or ready.
 */
const props = defineProps<{ status: NumberStatus }>()

const ICONS: Record<NumberStatus['state'], string> = {
  ready: 'fa-solid fa-circle-check',
  test: 'fa-solid fa-flask',
  pending: 'fa-solid fa-clock',
  limited: 'fa-solid fa-triangle-exclamation',
  blocked: 'fa-solid fa-ban',
}
const icon = computed(() => ICONS[props.status.state] ?? 'fa-solid fa-circle-info')
</script>

<template>
  <section class="wns" :class="`wns-${status.state}`" role="status" aria-label="Number status" :data-state="status.state">
    <p class="wns-headline">
      <font-awesome-icon :icon="icon" class="wns-icon" aria-hidden="true" />
      <span>{{ status.headline }}</span>
    </p>
    <ul v-if="status.details.length" class="wns-details">
      <li v-for="detail in status.details" :key="detail">{{ detail }}</li>
    </ul>
  </section>
</template>

<style scoped>
.wns {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid var(--border-color);
  border-left: 3px solid var(--wns-tone);
  border-radius: var(--radius-md, 8px);
  background: var(--o03);
  --wns-tone: var(--success-color);
}

.wns-test,
.wns-pending,
.wns-limited {
  --wns-tone: var(--warning-color);
}

.wns-blocked {
  --wns-tone: var(--error-color);
}

.wns-headline {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text);
}

.wns-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--wns-tone);
}

.wns-details {
  margin: 0;
  padding-left: 22px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--muted);
}
</style>
