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

<!-- Getting mail into a connected inbox: where to forward it (or the webhook
     URL), provider steps, Gmail's confirmation code, a test email that has
     to come back through forwarding, and where replies are sent from. -->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { toast } from 'vue-sonner'
import channelsService, { type EmailStatus } from '@/services/channels'
import CopyField from './CopyField.vue'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'

const props = defineProps<{
  accountId: string
  address: string
  status: EmailStatus
}>()

const emit = defineEmits<{ (e: 'status', status: EmailStatus): void }>()

/** How often the panel looks for the test email, and for how long */
const POLL_MS = 4000
const POLL_LIMIT_MS = 10 * 60 * 1000

const HINTS: Record<string, string> = {
  sender_rewritten: 'Mail arrives with your own address as the sender, so we can\'t tell who wrote. Use your provider\'s forwarding setting, not a Forward rule.',
  address_taken: 'Another ChatterMate account already uses this address.',
}

const PROVIDERS = [
  { id: 'gmail', label: 'Gmail', steps: [
    'In Gmail, open Settings → See all settings → Forwarding and POP/IMAP.',
    'Click Add a forwarding address and paste the address above.',
    'Gmail asks to confirm the address. We confirm it for you, then reload Gmail\'s settings.',
    'Choose Forward a copy of incoming mail, keep Gmail\'s copy, and save.',
  ] },
  { id: 'outlook', label: 'Outlook / Microsoft 365', steps: [
    'In the Microsoft 365 admin center, open Users → Active users and pick the mailbox.',
    'Under Mail → Email forwarding, forward all email to the address above and keep a copy.',
    'If the test doesn\'t arrive, allow external forwarding in Defender\'s outbound spam policy.',
  ] },
  { id: 'other', label: 'Other', steps: [
    'In your mail provider\'s settings, forward all mail for this address to the address above.',
    'Keep a copy in the mailbox.',
  ] },
] as const

const provider = ref<(typeof PROVIDERS)[number]['id']>('gmail')
const providerSteps = computed(() => PROVIDERS.find(p => p.id === provider.value)!.steps)

const hosted = computed(() => props.status.inbound_mode === 'hosted')
const forwardCode = computed(() => props.status.forward_code)
// Gmail's email as it came: only Google's own https links are made clickable
const GOOGLE_LINK = /^https:\/\/([a-z0-9-]+\.)*google\.com\//i
const messageParts = computed(() => (forwardCode.value?.message ?? '').split(/(https:\/\/\S+)/)
  .filter(Boolean).map(text => ({ text, link: GOOGLE_LINK.test(text) })))
const receiving = computed(() => props.status.state === 'receiving')
const hint = computed(() => (props.status.hint && HINTS[props.status.hint]) || '')
const sendingLine = computed(() => {
  const s = props.status
  if (s.send_mode === 'smtp') return `Replies are sent from ${s.from_address} through your mail server.`
  if (s.send_mode === 'platform' && s.reply_to) return `Replies are sent from ${s.from_address}, with replies going to ${s.reply_to}.`
  return `Replies are sent from ${s.from_address}.`
})

// On a plan with an AI-reply allowance, email replies always count toward it:
// each one is a real email we send, whoever's AI key wrote it
const { hasEnterpriseModule, subscriptionStore, initializeSubscriptionStore } = useEnterpriseFeatures()
const repliesCounted = computed(() => !!subscriptionStore.value.currentPlan?.plan?.max_messages)
onMounted(async () => {
  if (!hasEnterpriseModule) return
  await initializeSubscriptionStore()
  if (!subscriptionStore.value.currentPlan) await subscriptionStore.value.fetchCurrentPlan()
})

const sending = ref(false)
const waitingForTest = ref(false)
let pollTimer: ReturnType<typeof setTimeout> | null = null
let pollUntil = 0
// The hint showing when the test was sent: it stays until a test passes, so
// only a different one means this test found a problem
let hintAtSend: string | null = null
let verifiedAtSend: string | null = null

const stopPolling = () => {
  if (pollTimer) clearTimeout(pollTimer)
  pollTimer = null
  waitingForTest.value = false
}

const poll = async () => {
  try {
    const status = await channelsService.getEmailStatus(props.accountId)
    emit('status', status)
    const passed = !!status.verified_at && status.verified_at !== verifiedAtSend
    if (passed || (status.hint && status.hint !== hintAtSend)) {
      stopPolling()
      if (passed) toast.success('Forwarding works. Customer emails will reach your agent.')
      return
    }
  } catch {
    // Keep trying until the limit; one failed poll proves nothing
  }
  if (Date.now() > pollUntil) {
    stopPolling()
    toast.error('The test email hasn\'t arrived. Check forwarding and send another.')
    return
  }
  pollTimer = setTimeout(poll, POLL_MS)
}

const sendTest = async () => {
  try {
    sending.value = true
    const sent = await channelsService.sendEmailCheck(props.accountId)
    toast.success(`Test email sent to ${sent.sent_to}`)
    stopPolling()
    hintAtSend = props.status.hint ?? null
    verifiedAtSend = props.status.verified_at ?? null
    waitingForTest.value = true
    pollUntil = Date.now() + POLL_LIMIT_MS
    pollTimer = setTimeout(poll, POLL_MS)
  } catch (error: any) {
    toast.error(error?.response?.data?.detail || 'Could not send the test email')
  } finally {
    sending.value = false
  }
}

const switchingSender = ref(false)

// Stop sending through the inbox's own server: replies go from the default sender
const useDefaultSender = async () => {
  try {
    switchingSender.value = true
    const account = await channelsService.setEmailSending(props.accountId, { mode: 'default' })
    if (account.email) emit('status', account.email)
  } catch (error: any) {
    toast.error(error?.response?.data?.detail || 'Could not change how replies are sent')
  } finally {
    switchingSender.value = false
  }
}

onBeforeUnmount(stopPolling)
</script>

<template>
  <div class="email-setup">
    <div class="email-state" :class="receiving ? 'is-ok' : 'is-waiting'" role="status" data-testid="email-state">
      <span class="email-dot" aria-hidden="true" />
      <div>
        <strong v-if="receiving" data-testid="email-state-title">Connected: receiving email</strong>
        <strong v-else-if="waitingForTest" data-testid="email-state-title">Waiting for the test email…</strong>
        <strong v-else data-testid="email-state-title">Not receiving email yet</strong>
        <span v-if="receiving">Customer emails reach your agent.</span>
        <span v-else-if="!waitingForTest">Finish forwarding below, then send a test email.</span>
      </div>
    </div>

    <p v-if="hint" class="email-hint" role="alert">{{ hint }}</p>

    <template v-if="hosted && status.forward_address">
      <CopyField field-id="email-forward-address" :label="`Forward ${address} to`"
                 name="Forwarding address" :value="status.forward_address" />

      <div v-if="forwardCode && !receiving" class="email-code" data-testid="email-forward-code">
        <span v-if="forwardCode.confirmed_at">We confirmed Gmail's forwarding request. Reload Gmail's settings to turn it on.</span>
        <template v-else-if="forwardCode.confirm_url">
          <span>Gmail sent a confirmation link</span>
          <a class="email-btn" :href="forwardCode.confirm_url" target="_blank" rel="noopener noreferrer">Confirm in Gmail</a>
        </template>
        <template v-else-if="forwardCode.code">
          <span>Gmail confirmation code</span>
          <strong>{{ forwardCode.code }}</strong>
        </template>
        <div v-else-if="forwardCode.message" class="email-message">
          <span>Gmail sent this to confirm forwarding. Follow its steps:</span>
          <p><template v-for="(part, i) in messageParts" :key="i"><a v-if="part.link" :href="part.text" target="_blank"
               rel="noopener noreferrer">{{ part.text }}</a><template v-else>{{ part.text }}</template></template></p>
        </div>
      </div>

      <div v-if="!receiving" class="email-steps">
        <div class="email-tabs" role="tablist">
          <button v-for="p in PROVIDERS" :key="p.id" type="button" role="tab"
                  :aria-selected="provider === p.id" :class="{ active: provider === p.id }"
                  @click="provider = p.id">
            {{ p.label }}
          </button>
        </div>
        <ol>
          <li v-for="step in providerSteps" :key="step">{{ step }}</li>
        </ol>
      </div>
    </template>

    <CopyField v-else-if="status.webhook_url" field-id="email-webhook-url"
               label="Webhook URL — set this as your provider's inbound-parse URL" name="Webhook URL"
               :value="status.webhook_url" />

    <div class="email-test">
      <button type="button" class="email-btn" :disabled="sending || waitingForTest" @click="sendTest">
        {{ sending ? 'Sending…' : receiving ? 'Send another test' : 'Send test email' }}
      </button>
      <span class="email-note">We email {{ address }} and watch for it to come back.</span>
    </div>

    <p class="email-note" data-testid="email-sending">
      {{ sendingLine }}
      <button v-if="status.send_mode === 'smtp'" type="button" class="email-link"
              :disabled="switchingSender" @click="useDefaultSender">
        Use the default sender
      </button>
    </p>
    <p v-if="repliesCounted" class="email-note" data-testid="email-replies-counted">
      Each AI email reply uses one of your plan's AI replies, even with your own AI key.
    </p>
  </div>
</template>

<style scoped>
.email-setup {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 16px;
}

.email-state {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border-radius: var(--radius-btn, 8px);
  background: var(--warning-bg);
  border: 1px solid var(--warning-border);
}

.email-state.is-ok {
  background: var(--success-bg);
  border-color: color-mix(in srgb, var(--success-color) 35%, transparent);
}

.email-state strong {
  display: block;
  font-size: 15px;
}

.email-state span:not(.email-dot) {
  display: block;
  margin-top: 2px;
  font-size: 13px;
  color: var(--text-muted);
}

.email-dot {
  flex: none;
  width: 10px;
  height: 10px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--warning-color);
}

.is-ok .email-dot {
  background: var(--success-color);
}

.email-hint {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-btn, 8px);
  background: var(--warning-bg);
  border: 1px solid var(--warning-border);
  font-size: 13px;
  line-height: 1.5;
}

.email-code {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-radius: var(--radius-btn, 8px);
  background: var(--background-soft);
  border: 1px solid var(--border-color);
  font-size: 13px;
}

.email-message {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.email-message p {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: var(--text-muted);
}

.email-code a {
  flex-shrink: 0;
  text-decoration: none;
}

.email-code strong {
  font-size: 16px;
  letter-spacing: 0.08em;
  font-variant-numeric: tabular-nums;
}

.email-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.email-tabs button {
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid var(--border-color);
  background: transparent;
  color: var(--muted);
  font-size: 13px;
  cursor: pointer;
}

.email-tabs button.active {
  background: var(--background-soft);
  color: inherit;
  border-color: var(--accent-solid);
}

.email-steps ol {
  margin: 10px 0 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
}

.email-test {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.email-btn {
  padding: 8px 14px;
  border-radius: var(--radius-btn, 8px);
  border: 1px solid var(--border-color);
  background: var(--background-soft);
  color: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.email-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.email-link {
  padding: 0;
  border: none;
  background: none;
  color: var(--accent-color);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}

.email-note {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}
</style>
