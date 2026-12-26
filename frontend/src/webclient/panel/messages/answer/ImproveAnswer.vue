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
 * "Improve this answer" under an AI answer, in the dashboard's preview only: the
 * exchange goes to the dashboard, where the better answer is written. Renders
 * nothing for a visitor, or under a message that isn't an AI answer to someone.
 */
import { computed } from 'vue'
import { postToHost } from '../../../host-bridge'
import { previewTeaches } from '../../../frame-session'
import { IMPROVE_ANSWER, IMPROVE_ANSWER_MESSAGE, teachDraftAt } from '../../../../utils/teachDraft'
import type { Message } from '../../../../types/chat'

const props = defineProps<{ messages: Message[]; index: number }>()

const teaches = previewTeaches()
const draft = computed(() => (teaches ? teachDraftAt(props.messages, props.index) : null))
</script>

<template>
    <button v-if="draft" type="button" class="cm-improve cm-press" @click="postToHost({ type: IMPROVE_ANSWER_MESSAGE, ...draft })">{{ IMPROVE_ANSWER }}</button>
</template>

<style scoped>
.cm-improve {
    height: 30px;
    padding: 0 8px;
    border: 0;
    border-radius: var(--cm-radius-control, 8px);
    background: none;
    color: var(--cm-muted);
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
}
.cm-improve:hover { background: var(--cm-tint); color: var(--cm-text); }
</style>
