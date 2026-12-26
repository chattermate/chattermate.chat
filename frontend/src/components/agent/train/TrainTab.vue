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
/** The answers an agent was taught: add, find, edit, switch off and delete them. */
import { computed, onMounted, ref } from 'vue'
import { toast } from 'vue-sonner'
import { formatDistanceToNow } from 'date-fns'
import ActionMenu, { type ActionMenuItem } from '@/components/common/ActionMenu.vue'
import BaseModal from '@/components/common/BaseModal.vue'
import ToggleSwitch from '@/components/common/ToggleSwitch.vue'
import { useTaughtAnswers } from '@/composables/useTaughtAnswers'
import { permissionChecks } from '@/utils/permissions'
import type { TaughtAnswer } from '@/types/taughtAnswers'
import TeachAnswerDialog from './TeachAnswerDialog.vue'

const props = defineProps<{ agentId: string }>()
defineEmits<{ (e: 'test'): void }>()

/** Fewer than this fit on a screen without searching */
const SEARCH_FROM = 6
const MENU: ActionMenuItem[] = [{ id: 'edit', label: 'Edit' }, { id: 'delete', label: 'Delete' }]

const { answers, limits, full, loading, loadError, busy, load, keep, setEnabled, remove } = useTaughtAnswers(() => props.agentId)
const canTeach = permissionChecks.canTeachAgents()

const query = ref('')
/** null = closed, 'new' = blank form, otherwise the answer being edited */
const open = ref<TaughtAnswer | 'new' | null>(null)
const pendingDelete = ref<TaughtAnswer | null>(null)

const shown = computed(() => {
  const wanted = query.value.trim().toLowerCase()
  if (!wanted) return answers.value
  return answers.value.filter((a) => `${a.question}\n${a.answer}`.toLowerCase().includes(wanted))
})

function byline(taught: TaughtAnswer): string {
  if (!taught.enabled) return 'Off · Not used in answers'
  const when = formatDistanceToNow(new Date(taught.updated_at), { addSuffix: true })
  return taught.updated_by_name ? `${taught.updated_by_name} · ${when}` : when
}

function onSaved(saved: TaughtAnswer) {
  keep(saved)
  open.value = null
  toast.success(saved.enabled ? 'Saved. Your AI will use this answer.' : 'Saved. Switch it on to use it.')
}

function onMenu(id: string, taught: TaughtAnswer) {
  if (id === 'edit') open.value = taught
  else pendingDelete.value = taught
}

async function attempt(change: Promise<void>, done?: string) {
  try {
    await change
    if (done) toast.success(done)
  } catch (error) {
    toast.error((error as Error).message)
  }
}

function confirmDelete() {
  const taught = pendingDelete.value
  pendingDelete.value = null
  if (taught) void attempt(remove(taught), 'Answer deleted')
}

onMounted(load)
</script>

<template>
  <section class="agent-tab train-tab" aria-label="Train your AI">
    <div class="tab-head">
      <div>
        <h3 class="tab-title">Train your AI</h3>
        <p class="tab-sub">Answers you teach here come first. Your AI uses them in any language, on every channel.</p>
      </div>
      <button v-if="canTeach && answers.length" class="btn accent" :disabled="full" @click="open = 'new'">
        <font-awesome-icon icon="fa-solid fa-plus" /> Add answer
      </button>
    </div>

    <p v-if="loading && !answers.length" class="state" role="status">Loading your answers…</p>
    <div v-else-if="loadError" class="state error" role="alert">
      {{ loadError }} <button class="link" @click="load">Try again</button>
    </div>

    <div v-else-if="!answers.length" class="empty">
      <h4>{{ canTeach ? 'Teach your AI its first answer' : 'No answers yet' }}</h4>
      <p v-if="canTeach">Test your AI. When an answer isn't right, write the right one here.</p>
      <div v-if="canTeach" class="empty-actions">
        <button class="btn accent" @click="open = 'new'"><font-awesome-icon icon="fa-solid fa-plus" /> Add answer</button>
        <button class="btn" @click="$emit('test')">Test your AI</button>
      </div>
    </div>

    <template v-else>
      <input
        v-if="answers.length >= SEARCH_FROM || query"
        v-model="query"
        type="search"
        class="input search"
        placeholder="Search answers"
        aria-label="Search answers"
      />
      <p v-if="!shown.length" class="state">
        No answers match “{{ query.trim() }}”. <button class="link" @click="query = ''">Clear search</button>
      </p>
      <ul v-else class="list">
        <li v-for="taught in shown" :key="taught.id" class="item" :class="{ off: !taught.enabled }">
          <div class="text">
            <p class="question">{{ taught.question }}</p>
            <p class="answer">{{ taught.answer }}</p>
            <p class="byline">{{ byline(taught) }}</p>
          </div>
          <div v-if="canTeach" class="controls">
            <ToggleSwitch
              :model-value="taught.enabled"
              :label="`Use the answer to: ${taught.question}`"
              :disabled="busy.has(taught.id)"
              @update:model-value="attempt(setEnabled(taught, $event))"
            />
            <ActionMenu :label="`More for: ${taught.question}`" :items="MENU" trigger-class="more" @select="onMenu($event, taught)">
              <font-awesome-icon icon="fa-solid fa-ellipsis" />
            </ActionMenu>
          </div>
        </li>
      </ul>
      <p class="foot">
        <template v-if="full && limits">You have all {{ limits.answers }} answers. Delete one to add another.</template>
        <template v-else-if="canTeach">
          Want to check an answer? <button class="link" @click="$emit('test')">Test your AI</button>
        </template>
        <template v-else>Ask an admin to change these answers.</template>
      </p>
    </template>

    <TeachAnswerDialog
      v-if="open"
      :agent-id="agentId"
      :taught="open === 'new' ? null : open"
      :limits="limits"
      @saved="onSaved"
      @close="open = null"
    />
    <BaseModal v-if="pendingDelete" title="Delete this answer?" width="440px" @close="pendingDelete = null">
      <p class="modal-text">Your AI will stop using it.</p>
      <template #actions>
        <button class="btn ghost" @click="pendingDelete = null">Cancel</button>
        <button class="btn danger" @click="confirmDelete">Delete</button>
      </template>
    </BaseModal>
  </section>
</template>

<style scoped src="../actions/actions.css"></style>
<style scoped>
.train-tab { display: flex; flex-direction: column; gap: 18px; container: train-tab / inline-size; }
.state { margin: 0; font-size: 14px; color: var(--muted); }
.state.error { color: var(--c-coral); }
.empty { border: 1.5px dashed var(--o14); border-radius: var(--radius-card); padding: 28px 24px; }
.empty h4 { margin: 0 0 6px; font-size: 16px; }
.empty p { margin: 0 0 16px; font-size: 14px; color: var(--muted); }
.empty-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.search { box-sizing: border-box; max-width: 360px; }
.list { margin: 0; padding: 0; list-style: none; border: 1px solid var(--border-color); border-radius: 16px; }
.item { display: flex; gap: 16px; align-items: flex-start; justify-content: space-between; padding: 14px 16px; border-top: 1px solid var(--o06); }
.item:first-child { border-top: none; }
.text { min-width: 0; }
.text p { margin: 0; overflow-wrap: anywhere; }
.question { font-size: 14px; font-weight: 600; color: var(--text); }
.answer {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  overflow: hidden;
  margin-top: 4px !important;
  font-size: 14px;
  line-height: 1.5;
  color: var(--text3);
}
.byline { margin-top: 6px !important; font-size: 12.5px; color: var(--muted); }
.item.off .question, .item.off .answer { color: var(--muted); }
.controls { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.controls :deep(.more) { min-width: 32px; min-height: 32px; border: none; border-radius: 8px; background: none; color: var(--muted); cursor: pointer; }
.controls :deep(.more:hover) { background: var(--o06); color: var(--text); }
.foot { margin: 0; font-size: 13px; color: var(--muted); }
.link { padding: 0; border: none; background: none; color: var(--accent-ink); font: inherit; font-weight: 500; cursor: pointer; }
.link:hover { text-decoration: underline; }
.modal-text { margin: 0; font-size: 14px; color: var(--text3); }
@container train-tab (max-width: 560px) {
  .tab-head .btn, .search { width: 100%; max-width: none; justify-content: center; }
  .controls :deep(.more) { min-width: 44px; min-height: 44px; }
}
</style>
