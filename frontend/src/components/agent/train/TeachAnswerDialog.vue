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
 * Teach the AI one answer: a new one, one taught before, or a better version of
 * a reply it gave (`draft`). Used by the Train your AI tab and the inbox.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from 'vue'
import BaseModal from '@/components/common/BaseModal.vue'
import { useTeachForm } from '@/composables/useTeachForm'
import type { TaughtAnswer, TaughtAnswerLimits, TeachDraft } from '@/types/taughtAnswers'
import { IMPROVE_ANSWER } from '@/utils/teachDraft'

const props = withDefaults(defineProps<{
  agentId: string
  taught?: TaughtAnswer | null
  draft?: TeachDraft | null
  limits?: TaughtAnswerLimits | null
}>(), { taught: null, draft: null, limits: null })

const emit = defineEmits<{
  (e: 'saved', answer: TaughtAnswer): void
  (e: 'close'): void
}>()

const {
  editing, question, answer, saving, refusal, questionOver, answerOver, canSave, changed, canReplace,
  loadLimits, save, replaceCurrent, saveAsNew,
} = useTeachForm(() => props.agentId, props)

const id = useId()
const leaving = ref(false)
const refusalBox = ref<HTMLElement | null>(null)
const keepEditing = ref<HTMLButtonElement | null>(null)

const title = computed(() => {
  if (props.draft) return IMPROVE_ANSWER
  return props.taught ? 'Edit answer' : 'Add answer'
})
const tooLong = (count: number) => `Too long. Remove ${count} ${count === 1 ? 'character' : 'characters'}.`

async function finish(attempt: Promise<TaughtAnswer | null>) {
  const saved = await attempt
  if (saved) emit('saved', saved)
}

function close() {
  if (saving.value) return
  if (changed.value) leaving.value = true
  else emit('close')
}

// Focus stays in the dialog when the button that had it goes away or is
// disabled. It also brings the reason into view: on a phone it is below the fold
watch(refusal, async (reason) => {
  if (!reason) return
  await nextTick()
  refusalBox.value?.focus()
})
watch(leaving, async (asking) => {
  if (!asking) return
  await nextTick()
  keepEditing.value?.focus()
})

onMounted(loadLimits)
</script>

<template>
  <BaseModal :title="title" width="560px" @close="close">
    <form :id="`${id}-form`" class="teach" @submit.prevent="finish(save())">
      <div class="field">
        <label :for="`${id}-q`">When a visitor asks</label>
        <textarea
          :id="`${id}-q`"
          v-model="question"
          class="input"
          rows="2"
          placeholder="How much does it cost?"
          :readonly="saving"
          :data-autofocus="question ? undefined : ''"
          :aria-invalid="questionOver > 0"
          :aria-describedby="questionOver ? `${id}-q-long` : undefined"
        ></textarea>
        <p v-if="questionOver" :id="`${id}-q-long`" class="too-long">{{ tooLong(questionOver) }}</p>
      </div>

      <div v-if="draft" class="field">
        <span class="label">The AI said</span>
        <blockquote class="quote" tabindex="0">{{ draft.said }}</blockquote>
      </div>

      <div class="field">
        <label :for="`${id}-a`">The right answer</label>
        <textarea
          :id="`${id}-a`"
          v-model="answer"
          class="input"
          rows="5"
          placeholder="Write it the way you would say it."
          :readonly="saving"
          :data-autofocus="question ? '' : undefined"
          :aria-invalid="answerOver > 0"
          :aria-describedby="answerOver ? `${id}-a-long` : undefined"
        ></textarea>
        <p v-if="answerOver" :id="`${id}-a-long`" class="too-long">{{ tooLong(answerOver) }}</p>
        <button v-if="draft && !answer" type="button" class="link" @click="answer = draft.said">
          Use the AI's answer as a start
        </button>
      </div>

      <p v-if="draft" class="hint">This is not sent to the customer. Leave out names, emails and order numbers.</p>

      <div v-if="refusal" ref="refusalBox" class="refusal" role="alert" tabindex="-1">
        <p>{{ refusal.message }}</p>
        <blockquote v-if="refusal.current" class="quote" tabindex="0">{{ refusal.current.answer }}</blockquote>
        <button v-if="canReplace" type="button" class="btn" @click="finish(replaceCurrent())">Replace it with mine</button>
        <button v-else-if="refusal.code === 'deleted'" type="button" class="btn" @click="finish(saveAsNew())">Save as new</button>
      </div>
    </form>

    <template #actions>
      <template v-if="leaving">
        <span class="leave" role="alert">Leave without saving?</span>
        <button ref="keepEditing" type="button" class="btn ghost" @click="leaving = false">Keep editing</button>
        <button type="button" class="btn danger" @click="emit('close')">Leave</button>
      </template>
      <template v-else>
        <button type="button" class="btn ghost" :disabled="saving" @click="close">Cancel</button>
        <button type="submit" :form="`${id}-form`" class="btn accent" :disabled="!canSave">
          {{ saving ? 'Saving…' : editing ? 'Save changes' : 'Save' }}
        </button>
      </template>
    </template>
  </BaseModal>
</template>

<style scoped src="../actions/actions.css"></style>
<style scoped>
.teach {
  display: flex;
  flex-direction: column;
  gap: 16px;
  /* Scrolls on its own, so the title and Save stay in view; the side padding keeps focus rings whole */
  min-height: 0;
  margin: 0 -4px;
  padding: 8px 4px 4px;
  overflow-y: auto;
}
.teach > * { flex-shrink: 0; }
.field { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
.field label, .label { font-size: 13px; font-weight: 600; color: var(--text2); }
.input { box-sizing: border-box; font-family: inherit; line-height: 1.5; resize: vertical; }
.input[aria-invalid='true'] { border-color: var(--c-coral); }
.too-long { margin: 0; font-size: 12.5px; color: var(--c-coral); }
.hint { margin: 0; font-size: 12.5px; color: var(--muted); }
.quote {
  box-sizing: border-box;
  width: 100%;
  max-height: 132px;
  margin: 0;
  padding: 10px 12px;
  overflow-y: auto;
  border-left: 3px solid var(--o14);
  border-radius: 0 var(--radius-input) var(--radius-input) 0;
  background: var(--o03);
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--text3);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.link { padding: 0; border: none; background: none; color: var(--accent-ink); font-size: 13px; font-weight: 500; cursor: pointer; }
.link:hover { text-decoration: underline; }
.refusal {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--coral-border);
  border-radius: var(--radius-input);
  background: var(--coral-bg);
}
.refusal:focus { outline: none; }
.refusal p { margin: 0; font-size: 13.5px; color: var(--text); }
.leave { margin-right: auto; align-self: center; font-size: 14px; color: var(--text); }
@media (max-width: 768px) {
  .btn { min-height: 44px; }
  .input { font-size: 16px; }
}
</style>
