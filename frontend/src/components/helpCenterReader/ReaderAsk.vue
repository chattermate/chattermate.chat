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
*/
-->
<script setup lang="ts">
import { ref } from 'vue'
import { helpCenterReaderService } from '@/services/helpCenterReader'

// The same bounds the server holds the question to
const MIN_QUESTION_CHARS = 3
const MAX_QUESTION_CHARS = 500

const question = ref('')
const answer = ref('')
const error = ref('')
const asking = ref(false)

async function ask() {
  const text = question.value.trim()
  if (text.length < MIN_QUESTION_CHARS || asking.value) return
  asking.value = true
  error.value = ''
  answer.value = ''
  try {
    answer.value = await helpCenterReaderService.ask(text)
  } catch (failure) {
    error.value = (failure as Error).message
  } finally {
    asking.value = false
  }
}
</script>

<template>
  <section class="ask" aria-labelledby="reader-ask-title">
    <div class="ask__head">
      <svg class="ask__icon" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" /><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z" /></svg>
      <h2 id="reader-ask-title" class="ask__title">Ask AI</h2>
      <span class="ask__hint">Get a quick answer from your articles.</span>
    </div>
    <form class="ask__form" @submit.prevent="ask">
      <input
        v-model="question"
        class="ask__input"
        type="text"
        :maxlength="MAX_QUESTION_CHARS"
        placeholder="Ask a question about your help center"
        aria-label="Question for the help center's AI"
      />
      <button class="ask__button" type="submit" :disabled="asking || question.trim().length < MIN_QUESTION_CHARS">
        {{ asking ? 'Asking…' : 'Ask' }}
      </button>
    </form>
    <!-- Always there, so screen readers announce what appears in it -->
    <div aria-live="polite">
      <p v-if="answer" class="ask__answer">{{ answer }}</p>
      <p v-if="error" class="ask__error" role="alert">{{ error }}</p>
    </div>
  </section>
</template>

<style scoped>
.ask {
  padding: 16px;
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-card);
  background: var(--accent-bg-06);
}

.ask__head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 8px;
  margin-bottom: 12px;
}

.ask__icon {
  color: var(--accent-ink);
}

.ask__title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--text);
}

.ask__hint {
  font-size: 13px;
  color: var(--muted);
}

.ask__form {
  display: flex;
  gap: 8px;
}

.ask__input {
  flex: 1;
  min-width: 0;
  height: 42px;
  padding: 0 14px;
  border: 1px solid var(--o12);
  border-radius: var(--radius-input);
  background: var(--surface);
  color: var(--text);
  font: inherit;
  font-size: 14px;
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.ask__input::placeholder {
  color: var(--text-placeholder);
}

.ask__input:focus {
  outline: none;
  border-color: var(--accent-border);
  box-shadow: 0 0 0 3px var(--ring-focus);
}

.ask__button {
  height: 42px;
  padding: 0 20px;
  border: none;
  border-radius: var(--radius-btn);
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.ask__button:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--ring-focus);
}

.ask__button:disabled {
  opacity: 0.55;
  cursor: default;
}

.ask__answer {
  margin: 12px 0 0;
  padding: 14px 16px;
  border: 1px solid var(--o08);
  border-radius: var(--radius-md);
  background: var(--surface);
  font-size: 14px;
  line-height: 1.6;
  color: var(--text2);
  white-space: pre-line;
}

.ask__error {
  margin: 12px 0 0;
  font-size: 13.5px;
  color: var(--c-coral);
}

@media (prefers-reduced-motion: reduce) {
  .ask__input {
    transition: none;
  }
}
</style>
