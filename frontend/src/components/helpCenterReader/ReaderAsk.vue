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
    <h2 id="reader-ask-title" class="ask__title">Ask AI</h2>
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
  padding: 18px;
  border: 1px solid var(--o12);
  border-radius: 14px;
  background: var(--surface);
}

.ask__title {
  margin: 0 0 10px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
}

.ask__form {
  display: flex;
  gap: 8px;
}

.ask__input {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--o14);
  border-radius: 10px;
  background: var(--bg);
  color: var(--text);
  font: inherit;
  font-size: 14px;
}

.ask__button {
  padding: 10px 16px;
  border: none;
  border-radius: 10px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.ask__button:disabled {
  opacity: 0.6;
  cursor: default;
}

.ask__answer {
  margin: 12px 0 0;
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
</style>
