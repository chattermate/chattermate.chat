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
import { ref, computed, onMounted } from 'vue'
import { toast } from 'vue-sonner'
import channelsService, { type ChannelAccount, type EmailStatus, type SmsProviderInfo } from '@/services/channels'
import { agentService } from '@/services/agent'
import NoAgentNotice from './NoAgentNotice.vue'
import AgentKnowledgeNotice from './AgentKnowledgeNotice.vue'
import type { Agent } from '@/types/agent'
import CopyField from './CopyField.vue'
import EmailInboxSetup from './EmailInboxSetup.vue'
import EmailAddressNameField from './EmailAddressNameField.vue'

const props = defineProps<{
  channel: 'email' | 'sms' | 'line' | 'slack'
  // When set, the modal opens in "manage" mode for an already-connected
  // account: it skips credential entry and shows the webhook URL + agent.
  // Slack always uses this (it connects via OAuth, so only the agent step).
  existingAccount?: ChannelAccount | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'connected', account: ChannelAccount): void
  (e: 'updated', account: ChannelAccount): void
}>()

const FORMS = {
  email: {
    title: 'Connect Email',
    intro: 'Enter the address customers email. Next, you forward its mail to ChatterMate.',
    fields: [
      { key: 'inbound_address', label: 'Support email address', placeholder: 'support@yourcompany.com', secret: false },
      { key: 'smtp_host', label: 'SMTP host', placeholder: 'smtp.yourprovider.com', secret: false, smtp: true },
      { key: 'smtp_port', label: 'SMTP port', placeholder: '587', secret: false, optional: true, smtp: true },
      { key: 'smtp_username', label: 'SMTP username', placeholder: 'apikey / user', secret: false, smtp: true },
      { key: 'smtp_password', label: 'SMTP password', placeholder: '••••••••', secret: true, smtp: true },
      { key: 'from_email', label: 'From address (optional)', placeholder: 'defaults to the support address', secret: false, optional: true, smtp: true },
    ],
    connect: (v: Record<string, string>) => {
      const payload: any = { inbound_address: v.inbound_address }
      if (useWebhook.value) payload.inbound_mode = 'webhook'
      // Unticking it on a webhook inbox moves it to a forwarding address
      else if (props.existingAccount?.email?.hosting_available) payload.inbound_mode = 'hosted'
      if (offerAddressName.value && addressName.value) payload.address_name = addressName.value
      if (ownSmtp.value && v.smtp_host?.trim()) {
        payload.smtp_host = v.smtp_host.trim()
        if (v.smtp_port?.trim()) payload.smtp_port = Number(v.smtp_port)
        payload.smtp_username = v.smtp_username
        payload.smtp_password = v.smtp_password
        if (v.from_email?.trim()) payload.from_email = v.from_email.trim()
      }
      return channelsService.connectEmail(payload)
    },
  },
  sms: {
    title: 'Connect SMS',
    intro: 'Choose your SMS provider, enter the number to send from, and its API credentials. After connecting, set the URL shown as the number’s inbound-message webhook (SNS uses an HTTPS topic subscription).',
    // Fields are provider-specific and resolved dynamically (see activeFields)
    fields: [],
    connect: (v: Record<string, string>) => {
      const info = smsProviders.value.find(p => p.name === selectedProvider.value)
      const credentials: Record<string, string> = {}
      for (const f of info?.fields || []) {
        if (v[f.key]?.trim()) credentials[f.key] = v[f.key].trim()
      }
      return channelsService.connectSms({
        provider: selectedProvider.value,
        phone_number: v.phone_number,
        credentials,
      })
    },
  },
  line: {
    title: 'Connect LINE',
    intro: 'From the LINE Developers console (Messaging API channel), copy the channel secret and issue a channel access token. The webhook is configured automatically.',
    fields: [
      { key: 'channel_secret', label: 'Channel secret', placeholder: '••••••••', secret: true },
      { key: 'channel_access_token', label: 'Channel access token', placeholder: 'long-lived token', secret: true },
    ],
    connect: (v: Record<string, string>) => channelsService.connectLine({
      channel_secret: v.channel_secret, channel_access_token: v.channel_access_token }),
  },
  slack: {
    // Slack connects via OAuth (no credential form); this modal is only used
    // in manage mode to pick the answering agent.
    title: 'Slack',
    intro: 'Choose which AI agent answers your Slack mentions and DMs.',
    fields: [],
    connect: async () => { throw new Error('Slack connects via OAuth') },
  },
} as const

const form = computed(() => FORMS[props.channel])
// Email: an inbox keeps its address; another address is another inbox (Add inbox)
const lockedAddress = props.channel === 'email' ? props.existingAccount?.external_account_id ?? null : null
const values = ref<Record<string, string>>(lockedAddress ? { inbound_address: lockedAddress } : {})
const connecting = ref(false)
// In manage mode we start at the second step with the existing account
const account = ref<ChannelAccount | null>(props.existingAccount ?? null)
const isManage = computed(() => !!props.existingAccount)

// SMS providers (dynamic credential fields per provider)
const smsProviders = ref<SmsProviderInfo[]>([])
const selectedProvider = ref('twilio')

// Email: send replies through the inbox's own mail server instead of ours
const ownSmtp = ref(false)
// Email, advanced: receive through an inbound-parse webhook, not forwarding
const useWebhook = ref(props.existingAccount?.email?.inbound_mode === 'webhook')
const offerWebhook = computed(() => !isManage.value || !!props.existingAccount?.email?.hosting_available)
// Email, forwarding: the name of the address it gets, until it has one
const addressName = ref('')
const offerAddressName = computed(() => !useWebhook.value && !props.existingAccount?.email?.forward_address)

// The credential fields to render: dynamic for SMS, static otherwise
const activeFields = computed(() => {
  if (props.channel === 'email') return form.value.fields.filter(f => ownSmtp.value || !(f as any).smtp)
  if (props.channel !== 'sms') return form.value.fields
  const info = smsProviders.value.find(p => p.name === selectedProvider.value)
  return [
    { key: 'phone_number', label: 'Phone number / sender ID', placeholder: '+15551234567', secret: false },
    ...(info?.fields || []).map(f => ({
      key: f.key, label: f.label, placeholder: f.secret ? '••••••••' : '',
      secret: f.secret, optional: f.optional,
    })),
  ]
})

const agents = ref<Agent[]>([])
const selectedAgentId = ref('')
const savingAgent = ref(false)

onMounted(async () => {
  try {
    if (props.channel === 'sms') {
      smsProviders.value = await channelsService.listSmsProviders()
    }
    agents.value = await agentService.getOrganizationAgents()
    // Default the agent selector to the account's current agent, else the first
    selectedAgentId.value = String(
      props.existingAccount?.agent_id || agents.value[0]?.id || '')
  } catch (error) {
    console.error('Error loading modal data:', error)
  }
})

const connect = async () => {
  const missing = activeFields.value.filter(f => !(f as any).optional && !values.value[f.key]?.trim())
  if (missing.length > 0) {
    toast.error(`Please fill in: ${missing.map(f => f.label).join(', ')}`)
    return
  }
  try {
    connecting.value = true
    const trimmed = Object.fromEntries(
      Object.entries(values.value).map(([k, v]) => [k, v.trim()]))
    account.value = await form.value.connect(trimmed)
    // Connected now, even if the dialog is closed before an agent is picked
    emit('updated', account.value)
    const name = account.value.display_name || form.value.title.replace('Connect ', '')
    toast.success(lockedAddress ? `Saved ${name}` : `Connected ${name}`)
  } catch (error: any) {
    toast.error(error?.response?.data?.detail || `Failed to connect ${props.channel}`)
  } finally {
    connecting.value = false
  }
}

// Slack: a workspace installed before the app's current permissions reconnects to grant them
const slackInstallUrl = channelsService.getSlackInstallUrl()

// Slack: answer each top-level DM in its own thread (saved on change)
const dmThreads = ref(!!props.existingAccount?.dm_threads)
const savingDmThreads = ref(false)

const saveDmThreads = async () => {
  if (!account.value) return
  const wanted = dmThreads.value
  try {
    savingDmThreads.value = true
    account.value = await channelsService.setSlackDmThreads(account.value.id, wanted)
    emit('updated', account.value)
    toast.success(wanted ? 'Each direct message now gets its own thread.' : 'Direct messages now continue one conversation.')
  } catch (error: any) {
    dmThreads.value = !wanted
    toast.error(error?.response?.data?.detail || 'Failed to save Slack settings')
  } finally {
    savingDmThreads.value = false
  }
}

// Email: the setup panel refreshes the inbox's status while it waits for the test
const setEmailStatus = (status: EmailStatus) => {
  if (account.value) account.value = { ...account.value, email: status }
}

const saveAgent = async () => {
  if (!account.value || !selectedAgentId.value) return
  try {
    savingAgent.value = true
    const updated = await channelsService.setAccountAgent(account.value.id, selectedAgentId.value)
    toast.success('Agent assigned — this channel is live!')
    emit('connected', updated)
  } catch (error: any) {
    toast.error(error?.response?.data?.detail || 'Failed to assign agent')
  } finally {
    savingAgent.value = false
  }
}
</script>

<template>
  <!-- Intentionally no backdrop-click dismiss: these forms hold credentials
       the user is mid-entry on, so only the × / Cancel buttons close it. -->
  <div class="cc-modal">
    <div class="cc-modal-content" role="dialog" aria-modal="true" aria-labelledby="cc-modal-title">
      <div class="cc-modal-header">
        <h3 id="cc-modal-title">{{ isManage ? form.title.replace('Connect', 'Manage') : form.title }}</h3>
        <button class="cc-close-btn" aria-label="Close" @click="emit('close')">×</button>
      </div>

      <!-- Step 1: credentials -->
      <div v-if="!account" class="cc-modal-body">
        <p class="cc-intro">{{ lockedAddress ? 'Change how this inbox receives mail and sends replies.' : form.intro }}</p>

        <!-- SMS provider picker -->
        <div v-if="channel === 'sms'" class="cc-field">
          <label class="cc-label" for="cc-provider">SMS provider</label>
          <select id="cc-provider" v-model="selectedProvider" class="cc-input">
            <option v-for="p in smsProviders" :key="p.name" :value="p.name">{{ p.label }}</option>
          </select>
        </div>

        <div v-for="field in activeFields" :key="field.key" class="cc-field">
          <label class="cc-label" :for="`cc-${field.key}`">{{ field.label }}</label>
          <input
            :id="`cc-${field.key}`"
            v-model="values[field.key]"
            :type="field.secret ? 'password' : 'text'"
            class="cc-input"
            :placeholder="(field as any).placeholder"
            :name="`cc-${channel}-${field.key}`"
            :autocomplete="field.secret ? 'new-password' : 'off'"
            :readonly="field.key === 'inbound_address' && !!lockedAddress"
          />
          <span v-if="field.key === 'inbound_address' && lockedAddress" class="cc-check-hint" data-testid="email-address-locked">
            To answer another address, add an inbox.
          </span>
        </div>
        <EmailAddressNameField v-if="channel === 'email' && offerAddressName" v-model="addressName"
                               :inbound-address="values.inbound_address ?? ''" />
        <label v-if="channel === 'email'" class="cc-check" for="cc-own-smtp">
          <input id="cc-own-smtp" v-model="ownSmtp" type="checkbox" />
          <span>
            <strong>Send replies from my own mail server</strong>
            <span class="cc-check-hint">Optional. Replies then come from your address exactly.</span>
          </span>
        </label>
        <label v-if="channel === 'email' && offerWebhook" class="cc-check" for="cc-email-webhook">
          <input id="cc-email-webhook" v-model="useWebhook" type="checkbox" />
          <span>
            <strong>Receive through an inbound-parse webhook</strong>
            <span class="cc-check-hint">Advanced. For SendGrid, Mailgun or Brevo inbound parse, instead of forwarding.</span>
          </span>
        </label>
        <div class="cc-actions">
          <button class="cc-btn cc-btn-secondary" @click="emit('close')">Cancel</button>
          <button class="cc-btn cc-btn-primary" :disabled="connecting" @click="connect">
            <template v-if="lockedAddress">{{ connecting ? 'Saving…' : 'Save' }}</template>
            <template v-else>{{ connecting ? 'Connecting…' : 'Connect' }}</template>
          </button>
        </div>
      </div>

      <!-- Step 2: webhook URL (if applicable) + agent routing -->
      <div v-else class="cc-modal-body">
        <p class="cc-intro">
          <strong>{{ account.display_name }}</strong>
          {{ channel === 'email' && account.email?.state !== 'receiving' ? 'is added. Finish forwarding so your agent gets its mail.' : 'is connected.' }}
        </p>
        <EmailInboxSetup v-if="channel === 'email' && account.email" :account-id="account.id"
                         :address="account.external_account_id" :status="account.email"
                         @status="setEmailStatus" />
        <CopyField v-else-if="account.webhook_url" class="cc-field" field-id="cc-webhook-url"
                   label="Webhook URL — set this on your provider" name="Webhook URL"
                   :value="account.webhook_url" />
        <NoAgentNotice v-if="!account.agent_id" />
        <p v-if="channel === 'slack' && (account.needs_reconnect || account.permissions_outdated)" class="cc-reconnect" data-testid="slack-reconnect">
          <span>{{ account.needs_reconnect
            ? 'Slack stopped accepting this connection. Reconnect to resume replies.'
            : 'Reconnect Slack so the agent can follow the threads it\'s mentioned in.' }}</span>
          <a class="cc-btn cc-btn-secondary" :href="slackInstallUrl">Reconnect</a>
        </p>
        <label class="cc-label" for="cc-agent">AI agent that answers this channel</label>
        <select id="cc-agent" v-model="selectedAgentId" class="cc-input">
          <option v-for="agent in agents" :key="String(agent.id)" :value="String(agent.id)">
            {{ agent.display_name || agent.name }}
          </option>
        </select>
        <AgentKnowledgeNotice v-if="selectedAgentId" :agent-id="selectedAgentId" />
        <label v-if="channel === 'slack'" class="cc-check" for="cc-dm-threads">
          <input id="cc-dm-threads" v-model="dmThreads" type="checkbox"
                 :disabled="savingDmThreads" @change="saveDmThreads" />
          <span>
            <strong>Thread each direct message</strong>
            <span class="cc-check-hint">Every new DM to the bot starts its own conversation, answered in that message's thread. Replies in the thread continue it.</span>
          </span>
        </label>
        <div class="cc-actions">
          <button v-if="isManage && channel !== 'slack'" class="cc-btn cc-btn-secondary" @click="account = null">
            Reconfigure credentials
          </button>
          <button v-else class="cc-btn cc-btn-secondary" @click="emit('connected', account)">Skip for now</button>
          <button class="cc-btn cc-btn-primary" :disabled="savingAgent || !selectedAgentId" @click="saveAgent">
            {{ savingAgent ? 'Saving…' : 'Assign agent' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cc-modal {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.cc-modal-content {
  background: var(--background-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg, 12px);
  width: min(480px, calc(100vw - 32px));
  /* A connected inbox's steps run taller than a laptop screen: the body
     scrolls under the header, so × stays on screen */
  max-height: calc(100vh - 32px);
  display: flex;
  flex-direction: column;
  padding: 24px;
}

.cc-modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
  margin-bottom: 16px;
}

.cc-modal-body {
  min-height: 0;
  overflow-y: auto;
  /* Room for the 2px focus outline (offset 2px), which scrolling would clip */
  margin: 0 -4px;
  padding: 4px;
}

.cc-modal-header h3 {
  margin: 0;
  font-family: var(--font-display);
}

.cc-close-btn {
  background: none;
  border: none;
  font-size: 22px;
  cursor: pointer;
  color: var(--muted);
}

.cc-intro {
  margin: 0 0 16px;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.6;
}

.cc-field {
  margin-bottom: 12px;
}

.cc-label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 6px;
}

.cc-input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-btn, 8px);
  background: var(--background-soft);
  color: inherit;
  font-size: 14px;
}

.cc-input[readonly] {
  color: var(--muted);
  cursor: default;
}

.cc-check {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  margin-top: 16px;
  font-size: 14px;
  cursor: pointer;
}

.cc-check input {
  margin-top: 3px;
  accent-color: var(--accent-solid);
}

.cc-reconnect {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin: 0 0 16px;
  padding: 10px 12px;
  border-radius: var(--radius-md, 8px);
  background: var(--background-soft);
  border: 1px solid var(--border-color);
  font-size: 14px;
  line-height: 1.5;
}

.cc-reconnect .cc-btn {
  flex-shrink: 0;
  text-decoration: none;
}

.cc-check-hint {
  display: block;
  margin-top: 2px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}

.cc-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 20px;
}

.cc-btn {
  padding: 9px 16px;
  border-radius: var(--radius-btn, 8px);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid var(--border-color);
  background: var(--background-soft);
  color: inherit;
  white-space: nowrap;
}

.cc-btn-primary {
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border-color: transparent;
}

.cc-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
