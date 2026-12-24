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
 * The widget view: header, conversation and composer in one panel, drawn from the
 * widget controller its root provides. This view owns its DOM work: scrolling
 * (MessageList), focus and what survives the panel being hidden
 * (usePanelVisibility). The Ask AI palette (ASK_ANYTHING / AURORA, search-bar
 * trigger) shows instead for those styles.
 */
import { computed, inject, nextTick, ref, watch } from 'vue'
import { WIDGET_CTX, WIDGET_PREVIEW } from './controller'
import PanelHeader from './PanelHeader.vue'
import MessageList from './MessageList.vue'
import Composer from './Composer.vue'
import PanelFooter from './PanelFooter.vue'
import AskAiSurface from '../AskAiSurface.vue'
import NewChatConfirm from '../NewChatConfirm.vue'
import StatusBanner from './StatusBanner.vue'
import StartState from './StartState.vue'
import EmailCard from './EmailCard.vue'
import FrontScreen from './screens/FrontScreen.vue'
import ConversationEnded from './ConversationEnded.vue'
import PreviewModal from './PreviewModal.vue'
import HistoryScreen from './history/HistoryScreen.vue'
import PastConversation from './history/PastConversation.vue'
import { layerOpensChat, uiLayer } from '../ui-layer'
import { isPostcardStyle } from '../postcard-style'
import { usePanelVisibility } from '../../composables/usePanelVisibility'
import { usePanelActivity, usePanelCascade, usePanelExpand } from '../../composables/usePanelHostMotion'
import { useContentHeight } from '../../composables/useContentHeight'
import { usePhoneSheet } from '../../composables/usePhoneSheet'
import { postToHost } from '../host-bridge'
import { widgetLanguage } from '../widget-language'
// The shared widget surface first (markdown, message rows, header name); the panel's own rules build on it
import '../widget-surface.css'
import '../widget-panel.css'
import '../widget-panel-messages.css'
import '../widget-panel-answers.css'
import '../widget-panel-history.css'
import '../widget-panel-composer.css'
import '../widget-panel-start.css'
import '../widget-panel-postcard.css'
import '../widget-panel-cards.css'
import '../widget-panel-screens.css'
import '../widget-panel-shared.css'
import '../widget-motion.css'

const ctrl = inject(WIDGET_CTX)!
const {
    widgetId, showAuthError, themeVars, containerStyles, useAskAiPanel, submittingEmail,
    showLandingPage, landingPageData, showFullScreenForm, fullScreenFormData, awaitingEmail,
    shouldShowNewConversationOption, newChatArmed, canStartNewChat, startingNewChat, newChatError,
    messages, loadingHistory, loading, shownPrompt, journeyProgress, pendingConfirm, replyChips,
    awaitingHistory, hostCapabilities, history, heldForEmail,
} = ctrl

// The loader's motion: the open cascade, the expand, the working dot while hidden.
const { cascading, play: playCascade } = usePanelCascade()
// The dashboard preview has no embedding page to tell anything.
const toHost = inject(WIDGET_PREVIEW, false) ? () => {} : postToHost
const { expanded, resizing, toggleExpand } = usePanelExpand(toHost)
usePanelActivity(loading, ctrl.hostVisible, toHost)

const list = ref<InstanceType<typeof MessageList> | null>(null)
const composer = ref<InstanceType<typeof Composer> | null>(null)
// One email card, above the start state or the conversation: the field the visitor
// types in never remounts when the thread starts.
const emailCard = ref<InstanceType<typeof EmailCard> | null>(null)

// The field a visitor starts with: the email card while it shows, else the composer.
const focusField = () => {
    if (awaitingEmail.value && emailCard.value) emailCard.value.focus()
    else composer.value?.focus()
}

// The email was accepted while the visitor was in the card: carry them on to the
// composer instead of leaving focus on a field that is going away.
watch(awaitingEmail, (awaiting, wasAwaiting) => {
    if (awaiting || !wasAwaiting || !emailCard.value?.hasFocus()) return
    nextTick(() => composer.value?.focus())
})

const { report, focusIfShown } = usePanelVisibility(ctrl.hostVisible, {
    // A sheet shows what can be tapped first: a keyboard would cover it
    focus: () => { if (!isSheet.value) focusField() },
    onHide: () => list.value?.remember(),
    onShow: () => list.value?.restore(),
})

ctrl.registerView({
    // Live reveals and the page's SCROLL_TO_BOTTOM: follow only if at the bottom.
    scrollToBottom: () => list.value?.follow(),
    focusComposer: focusIfShown,
    // The visitor's own message always brings them to the end.
    afterSend: () => list.value?.scrollToBottom(),
    hostVisibilityReported: (open, how) => {
        report(open)
        if (open && how?.cascade) playCascade()
    },
})

// The widget cannot be used (not set up, or the visitor's session failed). Not while
// the email card's submit is still deciding: a refused email stays on the card
// (useEmailGate's recoverRefusal), and the panel must not flash away meanwhile.
const showBlocked = computed(() => showAuthError.value && !(awaitingEmail.value && submittingEmail.value))

const showWorkflowScreen = computed(() =>
    (showLandingPage.value && !!landingPageData.value) || (showFullScreenForm.value && !!fullScreenFormData.value))
// The composer stays beside the email card: a send waits for the email (useComposer).
const showComposer = computed(() => !shouldShowNewConversationOption.value)
// The chat UI layer's own: above the message box (the cart bar) and over the panel (the product sheet)
const composerTop = uiLayer.composerTop ?? []
const overlays = uiLayer.overlays ?? []

// The chat UI layer opens the chat itself: the email card then waits for the first
// message, and the window is as tall as what it shows.
const layerOpens = computed(layerOpensChat)
const postcard = computed(() => isPostcardStyle(ctrl.customization.value.chat_style))
const fitsContent = computed(() => layerOpens.value || postcard.value)

// The start state stands in for the conversation while there is nothing at all to
// show in it, for every chat style (the Ask Anything welcome included). It waits for
// a history on its way. The layer's screen, once shown, stays until the history has
// something: opening the chat asks for it, and what was picked meanwhile must not be lost.
const historyDue = computed(() => loadingHistory.value || awaitingHistory.value)
const nothingInThread = computed<boolean>((shown) =>
    messages.value.length === 0 && (!historyDue.value || (layerOpens.value && shown === true)) && !loading.value
    && !shownPrompt.value && !journeyProgress.value && !pendingConfirm.value && replyChips.value.length === 0)

const showEmailCard = computed(() =>
    awaitingEmail.value && (!layerOpens.value || !nothingInThread.value || heldForEmail.value))
watch(showEmailCard, (shown) => {
    if (!shown || !layerOpens.value || !heldForEmail.value) return
    // Asked for only now, so an empty field is no mistake yet
    if (!ctrl.emailInput.value.trim()) ctrl.emailGateError.value = ''
    nextTick(() => emailCard.value?.focus())
})

const panelEl = ref<HTMLElement | null>(null)
const bodyEl = ref<HTMLElement | null>(null)
const { isSheet, noteFocus } = usePhoneSheet({
    offered: computed(() => fitsContent.value && hostCapabilities.value.sheet),
    opening: nothingInThread,
    visible: ctrl.hostVisible,
})
// The short opening is the point of the Postcard style; there is more to see once there is a conversation
const canExpand = computed(() => hostCapabilities.value.expand && !(postcard.value && nothingInThread.value && !expanded.value))
useContentHeight({
    active: computed(() => fitsContent.value && hostCapabilities.value.contentHeight && (isSheet.value || !hostCapabilities.value.sheet)),
    paused: expanded,
    opening: nothingInThread,
    panel: panelEl,
    body: bodyEl,
    post: toHost,
})

// The panel's corners come from the theme, except where the display squares them (sidebars).
// The display styles' height: 100% resolves against a frame page with no height;
// the panel sizes itself to the frame instead (see .chat-container below).
const withoutHeight = ({ height: _height, ...rest }: Record<string, string>) => rest

const rootStyle = computed(() => ({
    ...withoutHeight(containerStyles.value as Record<string, string>),
    ...themeVars.value,
    borderRadius: containerStyles.value.borderRadius === '0' ? '0' : 'var(--cm-radius)',
}))
</script>

<template>
    <div
        v-if="widgetId || showBlocked"
        class="chat-container cm-surface cm-ui-2"
        :style="rootStyle"
        :lang="widgetLanguage.locale"
        :dir="widgetLanguage.dir"
    >
        <template v-if="useAskAiPanel && !showBlocked">
            <StatusBanner />
            <AskAiSurface />
        </template>
        <div v-else ref="panelEl" class="cm-panel" :class="{ 'cm-cascade': cascading, 'cm-resizing': resizing, 'cm-postcard': postcard }" @focusin="noteFocus">
            <FrontScreen v-if="showBlocked || showWorkflowScreen" :blocked="showBlocked" />
            <template v-else>
                <PanelHeader :can-expand="canExpand" :expanded="expanded" @expand="toggleExpand" />
                <StatusBanner />
                <NewChatConfirm
                    v-if="newChatArmed && canStartNewChat"
                    :busy="startingNewChat"
                    :error="newChatError"
                    @confirm="ctrl.confirmNewChat"
                    @cancel="ctrl.disarmNewChat"
                />
                <!-- Scrolls as a whole when the card and the start state outgrow a short
                     panel; the conversation scrolls itself (MessageList). -->
                <div ref="bodyEl" class="cm-panel__body">
                    <EmailCard v-if="showEmailCard" ref="emailCard" />
                    <PastConversation v-if="history.showing && history.viewing" />
                    <HistoryScreen v-else-if="history.showing" />
                    <Transition v-else name="cm-start" mode="out-in">
                        <StartState v-if="nothingInThread" />
                        <MessageList v-else ref="list" />
                    </Transition>
                </div>
                <div class="cm-panel__bottom">
                    <ConversationEnded v-if="shouldShowNewConversationOption" />
                    <template v-if="showComposer && !history.showing">
                        <component :is="part" v-for="(part, i) in composerTop" :key="i" />
                    </template>
                    <Composer v-if="showComposer && !history.showing" ref="composer" />
                    <PanelFooter />
                </div>
            </template>
            <PreviewModal />
            <component :is="overlay" v-for="(overlay, i) in overlays" :key="i" />
        </div>
    </div>
</template>

<style scoped>
.chat-container {
    width: 100%;
    /* The frame's page has no height of its own: fill the frame's viewport. The
       dashboard preview (1.7) mounts the panel in a sized box and overrides this. */
    height: 100vh;
    height: 100dvh;
    display: flex;
    flex-direction: column;
    position: relative;
    overflow: hidden;
}
.cm-panel {
    flex-grow: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    border-radius: inherit;
    overflow: hidden;
}
.cm-panel__body {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    overscroll-behavior: contain;
    display: flex;
    flex-direction: column;
}
</style>
