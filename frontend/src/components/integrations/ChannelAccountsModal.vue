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

<!-- A channel's connected accounts (WhatsApp numbers, email inboxes): which
     agent answers each, manage or disconnect one, and add another while the
     plan allows it. The connect form itself stays in the channel's own dialog;
     this only says which account. -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { toast } from 'vue-sonner'
import BaseModal from '@/components/common/BaseModal.vue'
import type { ChannelAccount } from '@/services/channels'
import { agentService } from '@/services/agent'
import { apiErrorMessage } from '@/utils/apiError'
import { accountLimitState } from '@/utils/channelAccounts'
import { ACCOUNT_LISTS, type AccountListChannel } from '@/utils/channelAccountLists'

const SUBSCRIPTION_PATH = '/settings/subscription'

const props = defineProps<{
  channel: AccountListChannel
  accounts: ChannelAccount[]
  /** The plan's limit; null = no limit (or unknown: the server still checks) */
  limit: number | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'add'): void
  (e: 'manage', account: ChannelAccount): void
  (e: 'disconnected', account: ChannelAccount): void
}>()

const list = computed(() => ACCOUNT_LISTS[props.channel])
const agentNames = ref<Record<string, string>>({})
const confirmingId = ref<string | null>(null)
const disconnectingId = ref<string | null>(null)

onMounted(async () => {
  try {
    const agents = await agentService.getOrganizationAgents()
    agentNames.value = Object.fromEntries(
      agents.map(agent => [String(agent.id), agent.display_name || agent.name]))
  } catch (error) {
    console.error('Error loading agents:', error)
  }
})

const state = computed(() => accountLimitState(props.accounts.length, props.limit, list.value.noun))

const nameOf = (account: ChannelAccount) => account.display_name || account.external_account_id

// Only reached for an account with an agent: the list's problem() covers one without
const agentLabel = (account: ChannelAccount) => {
  const name = agentNames.value[String(account.agent_id)]
  return [name ? `Answered by ${name}` : 'Agent assigned', list.value.detail(account)].filter(Boolean).join(' · ')
}

const disconnect = async (account: ChannelAccount) => {
  disconnectingId.value = account.id
  try {
    await list.value.disconnect(account.id)
    toast.success(`${nameOf(account)} disconnected`, { description: list.value.afterDisconnect(account) ?? undefined })
    emit('disconnected', account)
  } catch (error) {
    toast.error(apiErrorMessage(error, `Could not disconnect the ${list.value.noun.one}`))
  } finally {
    disconnectingId.value = null
    confirmingId.value = null
  }
}
</script>

<template>
  <BaseModal :title="list.title" width="560px" @close="emit('close')">
    <p class="ca-intro">{{ list.intro }}</p>

    <ul class="ca-list" :data-testid="list.testid">
      <li
        v-for="account in accounts"
        :key="account.id"
        class="ca-row"
        :data-testid="`${list.rowTestid}-${account.external_account_id}`"
      >
        <span class="ca-dot" :class="{ warn: list.problem(account) }" aria-hidden="true"></span>
        <div class="ca-main">
          <span class="ca-name" :title="nameOf(account)">{{ nameOf(account) }}</span>
          <span class="ca-meta" :class="{ warn: list.problem(account) }">
            {{ list.problem(account) ?? agentLabel(account) }}
          </span>
        </div>

        <div v-if="confirmingId === account.id" class="ca-actions">
          <span class="ca-confirm-text">Disconnect?</span>
          <button
            type="button"
            class="ca-btn ca-btn-danger"
            :disabled="disconnectingId === account.id"
            @click="disconnect(account)"
          >
            {{ disconnectingId === account.id ? 'Disconnecting…' : 'Disconnect' }}
          </button>
          <button type="button" class="ca-btn" @click="confirmingId = null">Cancel</button>
        </div>
        <div v-else class="ca-actions">
          <!-- An account that can't answer leads straight to its fix -->
          <button
            type="button"
            class="ca-btn"
            :class="{ 'ca-btn-primary': list.problem(account) }"
            :aria-label="`${list.actionLabel(account)} ${nameOf(account)}`"
            @click="emit('manage', account)"
          >
            {{ list.actionLabel(account) }}
          </button>
          <button
            type="button"
            class="ca-btn ca-btn-quiet"
            :aria-label="`Disconnect ${nameOf(account)}`"
            @click="confirmingId = account.id"
          >
            Disconnect
          </button>
        </div>
      </li>
    </ul>

    <template #actions>
      <div class="ca-footer">
        <span class="ca-usage" :data-testid="`${list.testid}-usage`">{{ state.usage }}</span>
        <div class="ca-footer-actions">
          <a v-if="state.atLimit" class="ca-upgrade" :href="SUBSCRIPTION_PATH">Upgrade for more</a>
          <button
            type="button"
            class="ca-btn ca-btn-primary"
            :disabled="state.atLimit"
            :title="state.atLimit ? state.limitText : undefined"
            @click="emit('add')"
          >
            {{ list.addLabel }}
          </button>
        </div>
      </div>
    </template>
  </BaseModal>
</template>

<style scoped>
.ca-intro {
  margin: 0 0 16px;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.6;
}

/* Scrolls on its own: BaseModal shrinks its body to fit the viewport but does
   not scroll it, so a long list would otherwise run under the footer. */
.ca-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
}


.ca-row {
  flex: none;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-btn, 8px);
  background: var(--background-soft);
}

.ca-dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-positive);
}

.ca-dot.warn {
  background: var(--c-warn);
}

.ca-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ca-name {
  font-weight: 600;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ca-meta {
  font-size: 12px;
  color: var(--muted);
}

.ca-meta.warn {
  color: var(--c-warn);
}

.ca-actions {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
}

.ca-confirm-text {
  font-size: 13px;
  color: var(--muted);
  margin-right: 2px;
}

.ca-btn {
  padding: 7px 12px;
  border-radius: var(--radius-btn, 8px);
  font-size: 13px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  border: 1px solid var(--border-color);
  background: var(--background-soft);
  color: inherit;
}

.ca-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ca-btn-quiet {
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}

.ca-btn-quiet:hover {
  color: var(--c-danger);
}

.ca-btn-danger {
  background: var(--c-danger);
  border-color: transparent;
  color: var(--on-danger);
}

.ca-btn-primary {
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border-color: transparent;
}

.ca-footer {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.ca-usage {
  font-size: 13px;
  color: var(--muted);
}

.ca-footer-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.ca-upgrade {
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-ink);
  text-decoration: none;
}

.ca-upgrade:hover {
  text-decoration: underline;
}

@media (max-width: 520px) {
  .ca-row {
    flex-wrap: wrap;
  }

  .ca-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
