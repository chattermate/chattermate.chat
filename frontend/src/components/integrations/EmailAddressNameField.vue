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

<!-- The name of a new inbox's forwarding address (name@domain): offered
     from the support address, editable, and checked as it is typed. Hidden
     when the server has no forwarding addresses. The model is the name the
     business typed, '' to let the server pick. -->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import channelsService, { type EmailAddressName } from '@/services/channels'

const props = defineProps<{ inboundAddress: string }>()
const chosen = defineModel<string>({ default: '' })

/** Wait for a pause in typing before checking */
const CHECK_DELAY_MS = 350
/** The server cuts longer names down */
const NAME_MAX = 20
const SUFFIX_PREVIEW = 'xxxx'

const hostingOff = ref(false)
const text = ref('')
// Typed by the user, so no longer replaced by the name we offer
const edited = ref(false)
const result = ref<EmailAddressName | null>(null)
const checking = ref(false)
const domain = ref('')
// Whether the address gets random characters after the name: kept while typing
const suffixed = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null
// Answers can arrive out of order; only the latest request's counts
let latest = 0

const check = async () => {
  const token = ++latest
  checking.value = true
  try {
    const answer = await channelsService.checkEmailAddressName({
      inbound_address: props.inboundAddress.trim(),
      name: edited.value ? text.value : '',
    })
    if (token !== latest) return
    result.value = answer
    if (answer.address) domain.value = answer.address.split('@')[1]
    if (answer.name) suffixed.value = answer.suffixed
    if (!edited.value) text.value = answer.name
  } catch (error: any) {
    if (token !== latest) return
    result.value = null
    if (error?.response?.status === 404) hostingOff.value = true
  } finally {
    if (token === latest) checking.value = false
  }
}

const scheduleCheck = () => {
  if (timer) clearTimeout(timer)
  timer = setTimeout(check, CHECK_DELAY_MS)
}

/** Letters, digits and hyphens only, as the address will be */
const clean = (value: string) => value.normalize('NFKD').replace(/[̀-ͯ]/g, '')
  .toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, NAME_MAX)

const onInput = (event: Event) => {
  const input = event.target as HTMLInputElement
  text.value = clean(input.value)
  input.value = text.value
  edited.value = true
  // No verdict until this text is checked; a check already on its way is stale
  latest++
  result.value = null
  scheduleCheck()
}

const useSuggestion = () => {
  text.value = result.value?.suggestion ?? ''
  edited.value = true
  check()
}

const kept = computed(() => !!result.value?.kept)
const shown = computed(() => !hostingOff.value)
const preview = computed(() => {
  if (!text.value || !domain.value) return ''
  const suffix = suffixed.value ? `-${SUFFIX_PREVIEW}` : ''
  return `${text.value}${suffix}@${domain.value}`
})
// A name the user is still typing has no verdict yet
const verdict = computed(() => (checking.value || !result.value || !text.value) ? null : result.value)

watch(() => props.inboundAddress, scheduleCheck)
watch([text, edited, kept], () => { chosen.value = edited.value && !kept.value ? text.value : '' })
onMounted(check)
onBeforeUnmount(() => { if (timer) clearTimeout(timer) })
</script>

<template>
  <div v-if="shown" class="email-name" data-testid="email-address-name">
    <label class="email-name-label" for="cc-address-name">Forwarding address</label>
    <template v-if="kept && result">
      <p class="email-name-kept" data-testid="email-address-name-kept"><strong>{{ result.address }}</strong></p>
      <span class="email-name-hint">Kept from before, so your forwarding still works.</span>
    </template>
    <template v-else>
      <div class="email-name-box">
        <input id="cc-address-name" class="email-name-input" :value="text" :maxlength="NAME_MAX"
               placeholder="yourcompany" autocomplete="off" spellcheck="false"
               aria-describedby="cc-address-name-hint" @input="onInput" />
        <span v-if="domain" class="email-name-domain">{{ suffixed ? `-${SUFFIX_PREVIEW}` : '' }}@{{ domain }}</span>
      </div>
      <span id="cc-address-name-hint" class="email-name-hint" aria-live="polite" data-testid="email-address-name-hint">
        <template v-if="verdict && !verdict.available">
          <span class="is-bad">{{ verdict.message }}</span>
          <button v-if="verdict.suggestion" type="button" class="email-name-suggest" @click="useSuggestion">
            Use {{ verdict.suggestion }}
          </button>
        </template>
        <template v-else-if="verdict?.suffixed">
          Customers see {{ preview }}. A few random characters are added.
        </template>
        <template v-else-if="verdict">
          <span class="is-ok">{{ preview }} is free.</span>
        </template>
        <template v-else-if="!text">Leave it empty and we'll pick one.</template>
      </span>
    </template>
  </div>
</template>

<style scoped>
.email-name {
  margin-bottom: 12px;
}

.email-name-label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 600;
}

.email-name-box {
  display: flex;
  align-items: center;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-btn, 8px);
  background: var(--background-soft);
}

.email-name-box:focus-within {
  border-color: var(--accent-solid);
}

.email-name-input {
  flex: 1;
  min-width: 0;
  padding: 10px 0 10px 12px;
  border: none;
  background: transparent;
  color: inherit;
  font-size: 14px;
  outline: none;
}

.email-name-domain {
  flex-shrink: 1;
  min-width: 0;
  padding-right: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: 14px;
}

.email-name-kept {
  margin: 0;
  font-size: 14px;
  overflow-wrap: anywhere;
}

.email-name-hint {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}

.is-ok {
  color: var(--success-color);
}

.is-bad {
  color: var(--error-color);
}

.email-name-suggest {
  margin-left: 6px;
  padding: 0;
  border: none;
  background: none;
  color: var(--accent-color);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}
</style>
