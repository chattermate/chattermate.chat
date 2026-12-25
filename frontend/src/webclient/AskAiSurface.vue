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
// The Ask AI palette wired to the widget controller (ASK_ANYTHING / AURORA, or the
// search-bar trigger), with what the page adds: the guide's card, its step message
// and replies, action receipts and the confirm card (#535).
import { computed, inject } from 'vue'
import AskAiPanel from './AskAiPanel.vue'
import JourneyPlan from './JourneyPlan.vue'
import ActionReceiptLine from './ActionReceiptLine.vue'
import ActionConfirmCard from './ActionConfirmCard.vue'
import ImproveAnswer from './panel/messages/answer/ImproveAnswer.vue'
import { WIDGET_CTX, WIDGET_PREVIEW } from './panel/controller'
import { PANEL_COPY } from './copy'

const ctrl = inject(WIDGET_CTX)!
const preview = inject(WIDGET_PREVIEW, false)
const {
    messages, newMessage, agentName, quickActions, customization, askAiSubtitle, placeholderText,
    isMessageInputEnabled, canTypeMessage, loading, showCitations, showAiDisclaimer,
    hostVisible, askAiHotkey, canStartNewChat, startingNewChat, newChatArmed, newChatError,
    journeyProgress, shownPrompt, replyChips, chipBusy, pendingConfirm, promptPlace,
} = ctrl

const setDraft = (text: string) => { ctrl.newMessage.value = text }
const replyLabels = computed(() => replyChips.value.map(chip => chip.label))
const pickReply = (index: number) => {
    const chip = replyChips.value[index]
    if (chip) ctrl.onPageChip(chip)
}
</script>

<template>
    <AskAiPanel
        :messages="messages"
        :draft="newMessage"
        :agent-name="agentName"
        :suggestions="quickActions"
        :welcome-title="customization.welcome_title"
        :welcome-subtitle="askAiSubtitle"
        :placeholder="placeholderText"
        :input-enabled="isMessageInputEnabled"
        :typing-enabled="canTypeMessage"
        :loading="loading && !pendingConfirm"
        :show-citations="showCitations"
        :disclaimer="showAiDisclaimer ? PANEL_COPY.aiDisclaimer : ''"
        :active="hostVisible"
        :hotkey="askAiHotkey"
        :can-start-new-chat="canStartNewChat"
        :starting-new-chat="startingNewChat"
        :new-chat-armed="newChatArmed"
        :new-chat-error="newChatError"
        :preview="preview"
        :page-message="shownPrompt?.message || ''"
        :page-message-before="promptPlace.isBefore"
        :page-replies="replyLabels"
        :page-replies-disabled="!isMessageInputEnabled || chipBusy"
        @page-reply="pickReply"
        @new-chat="ctrl.requestNewChat"
        @confirm-new-chat="ctrl.confirmNewChat"
        @cancel-new-chat="ctrl.disarmNewChat"
        :display-text="ctrl.displayText"
        :is-streaming="ctrl.isStreaming"
        @update:draft="setDraft"
        @send="ctrl.sendMessage"
        @ask="ctrl.sendQuickAction"
        @close="ctrl.minimizeWidget"
    >
        <template v-if="journeyProgress" #top>
            <JourneyPlan class="askai-guide" :progress="journeyProgress" @skip="ctrl.skipStep" @end="ctrl.dismissJourney" />
        </template>
        <template #afterTurn="{ index }">
            <ImproveAnswer v-if="!ctrl.isStreaming(index)" class="askai-improve" :messages="messages" :index="index" />
            <!-- What the turn above set off, threaded under it. -->
            <div v-if="ctrl.receiptsAfter(index + 1).length" class="askai-receipts">
                <ActionReceiptLine
                    v-for="(receipt, r) in ctrl.receiptsAfter(index + 1)"
                    :key="`receipt-${index}-${r}`"
                    :receipt="receipt"
                />
            </div>
        </template>
        <template v-if="pendingConfirm" #tail>
            <ActionConfirmCard :pending="pendingConfirm" @approve="ctrl.approveAction" @decline="ctrl.declineAction" />
        </template>
    </AskAiPanel>
</template>

<style scoped>
/* The palette pins the guide above its scroll area already: the chat panel's own
   sticky pin (full-width band, pulled into the padding) would only paint a band. */
.askai-guide {
    position: static;
    margin: 0;
    padding: 0;
    background: none;
}
.askai-improve { display: block; margin: 4px 0 18px -8px; }
.askai-receipts {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin: 8px 0 0 9px;
    padding: 2px 0 2px 14px;
    border-left: 2px solid var(--cm-border);
}
.askai-receipts :deep(.cm-receipt) { margin: 0; padding: 0; }
</style>
