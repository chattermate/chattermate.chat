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
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import type { Ticket } from '@/types/ticket'
import { formatSlaCountdown, ticketInitials } from './ticketMeta'
import { useUsers } from '@/composables/useUsers'
import { externalIdName } from '@/utils/customerIdentity'

const props = defineProps<{
  ticket: Ticket
  linkedSessionIds: string[]
  canManage: boolean
  /** An email given in the chat that may not be this customer's (unconfirmedEmail) */
  unconfirmedEmail?: string | null
}>()

const emit = defineEmits<{
  (e: 'assign', userId: string | null): void
  (e: 'set-customer', email: string, name?: string): void
}>()

const router = useRouter()
const { users, fetchUsers } = useUsers()
const isPickingAssignee = ref(false)

const isEditingCustomer = ref(false)
const customerEmailDraft = ref('')
const customerNameDraft = ref('')

function editCustomer(email = '', name = '') {
  customerEmailDraft.value = email
  customerNameDraft.value = name
  isEditingCustomer.value = true
}

function startCustomerEdit() {
  editCustomer(props.ticket.customer?.email || '', props.ticket.customer?.full_name || '')
}

function saveCustomer() {
  if (!customerEmailDraft.value.trim()) return
  emit('set-customer', customerEmailDraft.value, customerNameDraft.value)
  isEditingCustomer.value = false
}

onMounted(() => {
  if (props.canManage) fetchUsers().catch(() => {})
})

const sla = computed(() => formatSlaCountdown(props.ticket.sla_due_at, props.ticket.resolved_at))
const firstResponseMet = computed(() => !!props.ticket.first_response_at)

const customerLabel = computed(() => {
  const customer = props.ticket.customer
  return customer?.full_name || externalIdName(customer?.external_id) || 'Customer'
})

const assigneeName = computed(
  () => props.ticket.assignee?.full_name || props.ticket.assignee_name || null,
)

// CSAT is asked on close, through the linked conversation's rating prompt, so
// a ticket with no conversation is never asked at all. A reopened-then-closed
// ticket is asked again, hence the timestamp comparison rather than a plain
// "has a score" check — the newest ask is the one being waited on.
const csat = computed(() => {
  const { csat_score: score, csat_requested_at: asked, csat_responded_at: answered } = props.ticket
  const awaitingAnswer = !!asked && (!answered || new Date(asked) > new Date(answered))

  if (score != null && !awaitingAnswer) {
    return {
      state: 'scored' as const,
      score,
      label: `${score}/5`,
      color: score >= 4 ? 'var(--c-positive)' : score >= 3 ? 'var(--c-warn)' : 'var(--c-danger)',
    }
  }
  if (awaitingAnswer) {
    return { state: 'pending' as const, score: 0, label: 'Pending', color: 'var(--muted2)' }
  }
  return { state: 'not-requested' as const, score: 0, label: 'Not requested', color: 'var(--faint)' }
})

function openConversation() {
  // Linked oldest first: the last is where the customer is now
  const latest = props.linkedSessionIds[props.linkedSessionIds.length - 1]
  if (latest) {
    router.push({ path: '/conversations', query: { session: latest } })
  }
}

function pickAssignee(userId: string | null) {
  isPickingAssignee.value = false
  emit('assign', userId)
}
</script>

<template>
  <aside class="side-panel">
    <div class="panel-card">
      <div class="card-label">Assignee</div>
      <div class="assignee-row">
        <span class="avatar" :class="{ ai: !assigneeName }">
          {{ ticketInitials(assigneeName) }}
        </span>
        <div class="assignee-info">
          <div class="assignee-name">{{ assigneeName || 'ChatterMate AI' }}</div>
          <div class="assignee-sub">{{ assigneeName ? 'Human agent' : 'Unassigned — AI handles' }}</div>
        </div>
        <button v-if="canManage" class="change-btn" @click="isPickingAssignee = !isPickingAssignee">
          Change
        </button>
      </div>
      <div v-if="isPickingAssignee" class="assignee-picker">
        <button class="picker-option" @click="pickAssignee(null)">ChatterMate AI (unassign)</button>
        <button
          v-for="user in users"
          :key="user.id"
          class="picker-option"
          @click="pickAssignee(user.id)"
        >
          {{ user.full_name || user.email }}
        </button>
      </div>
    </div>

    <!-- An extension's cards about the ticket -->
    <slot />

    <div class="panel-card">
      <div class="card-label-row">
        <div class="card-label">Customer</div>
        <button
          v-if="canManage && !isEditingCustomer"
          class="change-btn"
          @click="startCustomerEdit"
        >
          {{ ticket.customer ? 'Edit' : 'Add' }}
        </button>
      </div>
      <template v-if="isEditingCustomer">
        <input
          v-model="customerEmailDraft"
          type="email"
          class="customer-input"
          placeholder="customer@company.com"
          maxlength="320"
        />
        <input
          v-model="customerNameDraft"
          class="customer-input"
          placeholder="Name (optional)"
          maxlength="200"
        />
        <div class="customer-edit-actions">
          <button class="customer-cancel" @click="isEditingCustomer = false">Cancel</button>
          <button
            class="customer-save"
            :disabled="!customerEmailDraft.trim()"
            @click="saveCustomer"
          >
            Save
          </button>
        </div>
      </template>
      <div v-else-if="ticket.customer" class="customer-row">
        <span class="customer-avatar">
          {{ customerLabel[0].toUpperCase() }}
        </span>
        <div>
          <div class="assignee-name">{{ customerLabel }}</div>
          <div v-if="ticket.customer.email" class="assignee-sub">{{ ticket.customer.email }}</div>
          <div v-if="ticket.customer.external_id" class="assignee-sub">ID {{ ticket.customer.external_id }}</div>
        </div>
      </div>
      <div v-else class="no-customer">
        No customer linked — notifications can't be sent for this ticket.
      </div>
      <!-- Linking leaves the name empty: this one's isn't theirs -->
      <div v-if="unconfirmedEmail && !isEditingCustomer" class="unconfirmed-email" role="note">
        <div class="assignee-sub">Email given in chat, not confirmed</div>
        <div class="unconfirmed-row">
          <span class="unconfirmed-address">{{ unconfirmedEmail }}</span>
          <button v-if="canManage" class="change-btn" @click="editCustomer(unconfirmedEmail)">Link</button>
        </div>
      </div>
    </div>

    <div v-if="linkedSessionIds.length" class="panel-card">
      <div class="card-label">Linked conversation</div>
      <button class="open-conversation" @click="openConversation">Open conversation →</button>
    </div>

    <div class="panel-card">
      <div class="card-label">SLA</div>
      <div class="sla-row">
        <span class="sla-label">First response</span>
        <span class="sla-value" :style="{ color: firstResponseMet ? 'var(--c-positive)' : 'var(--muted2)' }">
          <template v-if="firstResponseMet">
            <font-awesome-icon :icon="['fas', 'check']" /> Met
          </template>
          <template v-else>Pending</template>
        </span>
      </div>
      <div class="sla-row">
        <span class="sla-label">Resolution</span>
        <span class="sla-value mono" :style="{ color: sla.color }">{{ sla.label }}</span>
      </div>
    </div>

    <div class="panel-card">
      <div class="card-label">CSAT</div>
      <div class="csat-row">
        <span v-if="csat.state === 'scored'" class="csat-stars" :style="{ color: csat.color }">
          <font-awesome-icon
            v-for="star in 5"
            :key="star"
            :icon="[star <= csat.score ? 'fas' : 'far', 'star']"
          />
        </span>
        <span class="sla-value" :style="{ color: csat.color }">{{ csat.label }}</span>
      </div>
      <p class="csat-note">
        <template v-if="csat.state === 'scored'">Rated by the customer on the linked conversation.</template>
        <template v-else-if="csat.state === 'pending'">Asked on close — waiting for the customer to rate.</template>
        <template v-else-if="linkedSessionIds.length">Asked automatically when the ticket is closed.</template>
        <template v-else>No linked conversation to rate, so CSAT isn't collected for this ticket.</template>
      </p>
    </div>

    <div v-if="ticket.intent || ticket.ai_summary" class="panel-card">
      <div class="card-label">AI triage</div>
      <div v-if="ticket.intent" class="triage-row">
        <span class="sla-label">Intent</span>
        <span class="sla-value mono">{{ ticket.intent }}</span>
      </div>
      <div v-if="ticket.triage_confidence != null" class="triage-row">
        <span class="sla-label">Confidence</span>
        <span class="sla-value mono">{{ ticket.triage_confidence.toFixed(2) }}</span>
      </div>
      <p v-if="ticket.ai_summary" class="triage-summary">{{ ticket.ai_summary }}</p>
    </div>

    <div v-if="ticket.external_ref_id" class="panel-card">
      <div class="card-label">External reference</div>
      <a
        :href="ticket.external_ref_url || '#'"
        target="_blank"
        rel="noopener"
        class="external-ref"
      >
        {{ ticket.external_ref_type }} · {{ ticket.external_ref_id }}
      </a>
    </div>
  </aside>
</template>

<style scoped>
.side-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.panel-card {
  background: var(--surface);
  border: 1px solid var(--o08);
  border-radius: 13px;
  padding: 15px;
}
.card-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: var(--faint);
  margin-bottom: 11px;
}
.assignee-row,
.customer-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--c-coral);
  color: var(--on-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: var(--font-weight-bold);
  flex-shrink: 0;
}
.avatar.ai {
  border-radius: 9px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
}
.no-customer {
  font-size: 12px;
  color: var(--faint);
  line-height: 1.5;
}
.card-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.customer-input {
  width: 100%;
  padding: 8px 11px;
  background: var(--bg2);
  border: 1px solid var(--o10);
  border-radius: 9px;
  color: var(--text);
  font-size: 12.5px;
  outline: none;
  margin-bottom: 8px;
}
.customer-edit-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.customer-cancel {
  padding: 6px 12px;
  background: var(--o05);
  border: 1px solid var(--o10);
  color: var(--muted);
  border-radius: 8px;
  font-size: 12px;
  cursor: pointer;
}
.customer-save {
  padding: 6px 14px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border: none;
  border-radius: 8px;
  font-size: 12px;
  font-weight: var(--font-weight-semibold);
  cursor: pointer;
}
.customer-save:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.customer-avatar {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: var(--grad-purple-teal);
  color: var(--on-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: var(--font-weight-bold);
  font-family: var(--font-display);
  flex-shrink: 0;
}
.assignee-info {
  flex: 1;
  min-width: 0;
}
.assignee-name {
  font-size: 13px;
  font-weight: var(--font-weight-semibold);
  color: var(--text);
}
.assignee-sub {
  font-size: 11px;
  color: var(--faint);
  overflow: hidden;
  text-overflow: ellipsis;
}
.unconfirmed-email {
  margin-top: 12px;
  padding-top: 11px;
  border-top: 1px solid var(--o08);
}
.unconfirmed-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 4px;
}
.unconfirmed-address {
  min-width: 0;
  font-size: 13px;
  color: var(--text);
  overflow-wrap: anywhere;
}
/* An ID can be 255 characters without a space */
.customer-row .assignee-name,
.customer-row .assignee-sub { overflow-wrap: anywhere; }
.change-btn {
  font-size: 11.5px;
  color: var(--accent-ink);
  background: var(--accent-bg-08);
  border: none;
  padding: 4px 9px;
  border-radius: 7px;
  cursor: pointer;
}
.assignee-picker {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 200px;
  overflow-y: auto;
}
.picker-option {
  text-align: left;
  padding: 7px 10px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text3);
  font-size: 12.5px;
  cursor: pointer;
}
.picker-option:hover {
  background: var(--o05);
  color: var(--text);
}
.open-conversation {
  width: 100%;
  padding: 9px;
  background: var(--o05);
  border: 1px solid var(--o10);
  color: var(--text);
  border-radius: 9px;
  font-size: 12.5px;
  font-weight: var(--font-weight-semibold);
  cursor: pointer;
}
.open-conversation:hover {
  background: var(--o08);
}
.sla-row,
.triage-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 9px;
}
.sla-row:last-child,
.triage-row:last-child {
  margin-bottom: 0;
}
.sla-label {
  font-size: 12.5px;
  color: var(--text3);
}
.sla-value {
  font-size: 11.5px;
  font-weight: var(--font-weight-semibold);
}
.mono {
  font-family: var(--font-mono);
  font-size: 12px;
}
.csat-row {
  display: flex;
  align-items: center;
  gap: 9px;
}
.csat-stars {
  display: inline-flex;
  gap: 3px;
  font-size: 12px;
}
.csat-note {
  margin: 9px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--faint);
}
.triage-summary {
  margin: 10px 0 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text3);
}
.external-ref {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-teal);
  text-decoration: none;
}
</style>
