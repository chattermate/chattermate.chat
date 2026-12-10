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

<script setup lang="ts" name="WhatsAppBlockedNotice">
import { computed, ref } from 'vue'
import type { ChannelAccount } from '@/services/channels'
import { blockedAccounts, isTestNumberProblem } from '@/utils/sendProblem'
import { accountNamesSummary } from '@/utils/channelAccounts'
import BaseModal from '@/components/common/BaseModal.vue'
import SendProblemGuide from '@/components/integrations/SendProblemGuide.vue'

/**
 * One slim line above the inbox list while a WhatsApp number can't reach
 * customers: Meta blocks it, or it's only a test number. Not dismissible: every reply the AI or the team sends
 * from it fails until the business fixes it in Meta, and it goes away by
 * itself once a reply is delivered.
 */
const props = defineProps<{ accounts: ChannelAccount[] }>()

const blocked = computed(() => blockedAccounts(props.accounts))
const guideOpen = ref(false)

const accountName = (a: ChannelAccount) => a.display_name || a.external_account_id
const namesOf = (accounts: ChannelAccount[]) =>
  accountNamesSummary(accounts.map(a => ({ ...a, display_name: accountName(a) })))
const testNumbers = computed(() => blocked.value.filter(isTestNumberProblem))
const metaBlocked = computed(() => blocked.value.filter(a => !isTestNumberProblem(a)))
// The same sentence for every blocking code: the fix is in their Meta account
const metaSide = computed(() => metaBlocked.value[0]?.send_problem_advice?.meta_side ?? '')
</script>

<template>
  <div v-if="blocked.length" class="wab" role="status" data-testid="whatsapp-blocked-strip">
    <font-awesome-icon icon="fa-brands fa-whatsapp" class="wab-icon" aria-hidden="true" />
    <p class="wab-text">
      <span v-if="metaBlocked.length" class="wab-line">
        <strong>Meta is blocking WhatsApp replies from {{ namesOf(metaBlocked) }}.</strong>
        {{ metaSide }}
      </span>
      <span v-if="testNumbers.length" class="wab-line">
        <strong>Meta test numbers can't message your customers: {{ namesOf(testNumbers) }}.</strong>
        Connect your own WhatsApp number to reply to everyone.
      </span>
    </p>
    <button type="button" class="wab-cta" @click="guideOpen = true">How to fix</button>

    <BaseModal v-if="guideOpen" title="Fix WhatsApp replies" width="520px" @close="guideOpen = false">
      <div class="wab-guides">
        <div v-for="account in blocked" :key="account.id" class="wab-guide">
          <h4 v-if="blocked.length > 1" class="wab-name">{{ accountName(account) }}</h4>
          <SendProblemGuide :advice="account.send_problem_advice!" />
        </div>
      </div>
    </BaseModal>
  </div>
</template>

<style scoped>
.wab {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 8px 12px 0;
  padding: 6px 6px 6px 12px;
  background: var(--warning-bg);
  border: 1px solid var(--warning-border);
  border-radius: var(--radius-md);
  color: var(--text);
}

.wab-icon {
  color: var(--warning);
  flex-shrink: 0;
}

.wab-text {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.wab-line {
  display: block;
}

.wab-line + .wab-line {
  margin-top: 4px;
}

.wab-text strong {
  font-weight: var(--font-weight-semibold);
}

.wab-cta {
  flex-shrink: 0;
  padding: 5px 10px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border: none;
  border-radius: var(--radius-btn);
  font-size: 12.5px;
  font-weight: 600;
  font-family: var(--font-sans);
  white-space: nowrap;
  cursor: pointer;
  transition: var(--transition-fast);
}

.wab-guides {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.wab-name {
  margin: 0 0 8px;
  font-size: 14px;
  color: var(--text);
}
</style>
