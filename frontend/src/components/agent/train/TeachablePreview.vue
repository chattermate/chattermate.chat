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
 * The agent's real chat widget, to test it in. Under each AI answer it offers
 * "Improve this answer" to whoever can teach the agent; the widget posts the
 * exchange here, and the better answer is written in the dashboard's own dialog.
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { toast } from 'vue-sonner'
import TeachAnswerDialog from './TeachAnswerDialog.vue'
import { permissionChecks } from '@/utils/permissions'
import { postedTeachDraft, TEACH_PARAM } from '@/utils/teachDraft'
import type { TeachDraft } from '@/types/taughtAnswers'

const props = defineProps<{ agentId: string; frameUrl: string }>()

const canTeach = permissionChecks.canTeachAgents()
const src = computed(() => (canTeach ? `${props.frameUrl}?${TEACH_PARAM}=1` : props.frameUrl))
const frame = ref<HTMLIFrameElement | null>(null)
const teaching = ref<TeachDraft | null>(null)

function onMessage(event: MessageEvent) {
  // Only our own preview, and never over an answer being written
  if (!canTeach || teaching.value || !frame.value || event.source !== frame.value.contentWindow) return
  teaching.value = postedTeachDraft(event.data)
}
onMounted(() => window.addEventListener('message', onMessage))
onBeforeUnmount(() => window.removeEventListener('message', onMessage))

function onTaught() {
  teaching.value = null
  toast.success('Saved. Ask again to see the new answer.')
}
</script>

<template>
  <iframe
    ref="frame"
    :src="src"
    class="widget-preview"
    frameborder="0"
    title="Widget Preview"
    allow="clipboard-write *"
  ></iframe>
  <TeachAnswerDialog
    v-if="teaching"
    :agent-id="agentId"
    :draft="teaching"
    @saved="onTaught"
    @close="teaching = null"
  />
</template>

<style scoped>
.widget-preview {
    width: 100%;
    max-width: 384px;
    height: 560px;
    border: none;
    background: none;
    border-radius: var(--radius-lg);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.1);
}
</style>
