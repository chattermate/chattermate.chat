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
 * Sets a password with a code sent by email (hosted edition): from the login
 * page, and from User Settings for someone who has no password to type there,
 * having signed up with Google or Microsoft.
 */
import { onBeforeUnmount, ref } from 'vue'
import BaseModal from '@/components/common/BaseModal.vue'
import PasswordStrengthMeter from '@/components/common/PasswordStrengthMeter.vue'
import { useForgotPassword } from '@/composables/useForgotPassword'

const props = defineProps<{
  /** The signed-in person's address; asked for when missing. */
  accountEmail?: string
}>()

const emit = defineEmits<{
  /** The password is set, for this address. */
  (e: 'reset', email: string): void
  (e: 'close'): void
}>()

/** How long the success message stays up before the dialog closes itself. */
const CLOSE_AFTER_MS = 2000
const CODE_LENGTH = 6
const title = props.accountEmail ? 'Set a password' : 'Reset Password'

const {
  isLoading, error, success, currentStep, email, otp, newPassword, confirmPassword,
  passwordValidation, requestPasswordReset, verifyAndResetPassword, goBackToEmailStep,
} = useForgotPassword(props.accountEmail)

const done = ref(false)
let closeTimer: ReturnType<typeof setTimeout> | undefined

const submitPassword = async () => {
  if (isLoading.value || done.value) return
  if (!(await verifyAndResetPassword())) return
  done.value = true
  emit('reset', email.value)
  closeTimer = setTimeout(() => emit('close'), CLOSE_AFTER_MS)
}

onBeforeUnmount(() => clearTimeout(closeTimer))
</script>

<template>
  <BaseModal :title="title" width="500px" persistent @close="emit('close')">
    <form v-if="currentStep === 1" class="reset-form" @submit.prevent="requestPasswordReset">
      <p v-if="accountEmail" class="reset-intro">We'll email a code to <strong>{{ accountEmail }}</strong>.</p>
      <template v-else>
        <p class="reset-intro">Enter your email address and we'll send you a verification code to reset your password.</p>
        <div class="reset-field">
          <label for="reset-email">Email Address</label>
          <input
            id="reset-email"
            data-autofocus
            v-model="email"
            type="email"
            autocomplete="email"
            required
            placeholder="Enter your email"
            :disabled="isLoading"
          />
        </div>
      </template>

      <p v-if="error" class="reset-error" role="alert">{{ error }}</p>

      <button type="submit" class="reset-submit" :disabled="isLoading || !email">
        {{ isLoading ? 'Sending...' : 'Send Verification Code' }}
      </button>
    </form>

    <form v-else class="reset-form" @submit.prevent="submitPassword">
      <p class="reset-intro">Enter the verification code sent to your email and your new password.</p>

      <div class="reset-field">
        <label for="reset-code">Verification Code</label>
        <input
          id="reset-code"
          v-model="otp"
          type="text"
          inputmode="numeric"
          autocomplete="one-time-code"
          required
          placeholder="Enter 6-digit code"
          :maxlength="CODE_LENGTH"
          :disabled="isLoading || done"
        />
      </div>

      <div class="reset-field">
        <label for="reset-new-password">New Password</label>
        <input
          id="reset-new-password"
          v-model="newPassword"
          type="password"
          autocomplete="new-password"
          required
          placeholder="Enter new password"
          :disabled="isLoading || done"
        />
        <PasswordStrengthMeter :strength="passwordValidation" />
      </div>

      <div class="reset-field">
        <label for="reset-confirm-password">Confirm Password</label>
        <input
          id="reset-confirm-password"
          v-model="confirmPassword"
          type="password"
          autocomplete="new-password"
          required
          placeholder="Confirm new password"
          :disabled="isLoading || done"
        />
      </div>

      <p v-if="error" class="reset-error" role="alert">{{ error }}</p>
      <!-- "If the email exists…" is for someone we can't recognise -->
      <p v-else-if="success && (done || !accountEmail)" class="reset-success" role="status">{{ success }}</p>

      <div class="reset-actions">
        <button type="button" class="reset-back" :disabled="isLoading || done" @click="goBackToEmailStep">Back</button>
        <button
          type="submit"
          class="reset-submit"
          :disabled="isLoading || done || !otp || !newPassword || !confirmPassword"
        >
          {{ isLoading ? 'Saving...' : title }}
        </button>
      </div>
    </form>
  </BaseModal>
</template>

<style scoped>
.reset-form {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.reset-intro {
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
  color: var(--muted);
}

.reset-intro strong {
  color: var(--text);
  overflow-wrap: anywhere;
}

.reset-field label {
  display: block;
  margin-bottom: 9px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text3);
}

.reset-field input {
  width: 100%;
  padding: 13px 15px;
  background: var(--o04);
  border: 1px solid var(--o12);
  border-radius: var(--radius-input);
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 14px;
  transition: var(--transition-fast);
}

.reset-field input::placeholder {
  color: var(--faint);
}

.reset-field input:focus {
  outline: none;
  border-color: var(--accent-ink);
  box-shadow: var(--ring-focus);
}

.reset-field input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.reset-error,
.reset-success {
  margin: 0;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 13.5px;
}

.reset-error {
  color: var(--error-color);
  background: var(--error-color-soft);
}

.reset-success {
  color: var(--success-color);
  background: var(--success-color-soft);
}

.reset-actions {
  display: flex;
  gap: 12px;
}

.reset-submit,
.reset-back {
  flex: 1;
  padding: 13px;
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  font-family: var(--font-sans);
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  transition: var(--transition-fast);
}

.reset-submit {
  background: var(--accent-solid);
  color: var(--on-accent-solid);
}

.reset-back {
  background: var(--o06);
  border-color: var(--o12);
  color: var(--text3);
}

.reset-submit:hover:not(:disabled) {
  filter: brightness(1.05);
}

.reset-back:hover:not(:disabled) {
  background: var(--o10);
  color: var(--text);
}

.reset-submit:disabled,
.reset-back:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
