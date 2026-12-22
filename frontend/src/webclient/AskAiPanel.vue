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

<!--
  The Ask AI surface used by the ASK_ANYTHING and AURORA chat styles: a command
  palette, not a chat bubble. One input pinned at the top, suggested questions while
  it's empty, and answers streaming underneath with their sources — the shape people
  know from every "Ask AI" search box.

  Presentational only: all state and socket work stays in WidgetBuilder, which passes
  it in and handles the emitted intents. Colours come from the --cm-* theme tokens
  (widget-theme.ts), so both styles and any custom accent are handled for free.

  What the page adds (a guide's card, its step message and replies, action receipts,
  a confirm card) is drawn here too, through props and slots, so an Ask anything
  visitor never has to leave the palette for the chat panel (#535).
-->

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { renderMarkdown } from './markdown'
import { postToHost } from './host-bridge'
import NewChatConfirm from './NewChatConfirm.vue'
import { BRAND_NAME, PANEL_COPY } from './copy'
import { serverText } from './widget-language'
import { citationLabel, citationTooltip, uniqueCitations } from './citations'
import { followUpsOf } from './panel/answer-extras'
import AskAiChoices from './AskAiChoices.vue'
import type { Message } from '../types/chat'
import type { WidgetMessage } from '../types/widget'

const props = defineProps<{
    messages: Message[]
    draft: string
    agentName: string
    suggestions: string[]
    welcomeTitle?: string
    welcomeSubtitle?: string
    placeholder: string
    /** Whether a message may be sent: false while a reply is in flight. */
    inputEnabled: boolean
    /** Whether the field accepts typing. Stays true while a reply is in flight —
     *  disabling the input blurs it, which cost the visitor their cursor after
     *  every reply (#316). Defaults to inputEnabled for callers that don't care. */
    typingEnabled?: boolean
    loading: boolean
    showCitations: boolean
    disclaimer?: string
    /** Whether the embedder is actually showing the widget — gates autofocus. */
    active: boolean
    /** False when the site disabled the ⌘K chord. */
    hotkey: boolean
    /** Typewriter reveal, keyed by index into `messages` (see useTypewriter). */
    displayText: (index: number, fullText: string) => string
    isStreaming: (index: number) => boolean
    /** The "New chat" control (shown once there is a conversation to leave). */
    canStartNewChat: boolean
    /** The dashboard preview: no embedding page to size or take keys from. */
    preview?: boolean
    startingNewChat: boolean
    /** Armed = the confirmation is showing (ending a chat can't be undone). */
    newChatArmed: boolean
    /** Set when the last attempt to start a new chat failed. */
    newChatError?: string
    /** The page's own message (ChatterMate.prompt or a guide's step), '' when none. */
    pageMessage?: string
    /** Where it sits: before this message, or after the last one when none matches. */
    pageMessageBefore?: (message: Message) => boolean
    /** The replies the page offers with it; picking one emits pageReply with its index. */
    pageReplies?: string[]
    pageRepliesDisabled?: boolean
}>()

const emit = defineEmits<{
    (e: 'update:draft', value: string): void
    (e: 'send'): void
    (e: 'ask', question: string): void
    (e: 'close'): void
    (e: 'newChat'): void
    (e: 'confirmNewChat'): void
    (e: 'cancelNewChat'): void
    (e: 'pageReply', index: number): void
}>()

defineSlots<{
    /** Pinned above everything else: the guide's card. */
    top?: () => unknown
    /** After the message at `index` (what an action did, as it ran). */
    afterTurn?: (scope: { index: number }) => unknown
    /** Below the conversation: a card the visitor has to answer. */
    tail?: () => unknown
}>()

const inputEl = ref<HTMLInputElement | null>(null)
const bodyEl = ref<HTMLElement | null>(null)
const topEl = ref<HTMLElement | null>(null)
const contentEl = ref<HTMLElement | null>(null)

// Questions, answers and system notes. Interactive kinds (forms, ratings, product
// cards) never reach here: WidgetBuilder falls the whole conversation back to the
// chat panel rather than let this surface drop them.
// The original index travels with each turn: useTypewriter keys its reveal state by
// position in the unfiltered `messages` array.
const RENDERABLE = ['user', 'bot', 'agent', 'system']
const turns = computed(() =>
    props.messages
        .map((message, index) => ({ message, index }))
        .filter(({ message }) => RENDERABLE.includes(message.message_type))
)

const placedBefore = (message: Message) => !!props.pageMessage && !!props.pageMessageBefore?.(message)
const pageMessageLast = computed(() =>
    !!props.pageMessage && !turns.value.some(({ message }) => placedBefore(message)))

const hasConversation = computed(() => turns.value.length > 0 || !!props.pageMessage)

/** A reply the visitor tapped on a page step (useHostPrompt marks it), not a question they asked. */
const isPickedReply = (message: Message) => message.message_type === 'user' && message.attributes?.source === 'journey'

// The latest answer's follow-up choices, once it has typed out (#535): a tap asks it.
const followUps = computed(() => {
    const lastIndex = props.messages.length - 1
    const last = props.messages[lastIndex]
    if (!last || last.message_type !== 'bot' || props.loading || props.isStreaming(lastIndex)) return []
    return followUpsOf(last as WidgetMessage)
})

const onInput = (event: Event) => {
    emit('update:draft', (event.target as HTMLInputElement).value)
}

const submit = () => {
    // The typing gate, not the sending one: a message typed during a reply has to
    // reach the parent, which decides whether to send it now or hold it (#316).
    if (!(props.typingEnabled ?? props.inputEnabled) || !props.draft.trim()) return
    emit('send')
}

const askSuggestion = (question: string) => {
    if (!props.inputEnabled) return
    emit('ask', question)
}

// Esc closes from inside the palette. The loader's own handler lives on the host page
// and can't see keys pressed in this iframe, so without this the shortcut would die
// the moment the input takes focus — which is immediately.
const isMac = typeof navigator !== 'undefined' && /Mac|iPod|iPhone|iPad/.test(navigator.platform || '')

const onKeydown = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
        event.preventDefault()
        emit('close')
        return
    }
    // Same chord that opened it closes it. Platform-specific on purpose: Ctrl+K on
    // macOS is kill-to-end-of-line inside a text field, and this listener sits on a
    // surface whose input is focused.
    const chord = isMac ? (event.metaKey && !event.ctrlKey) : (event.ctrlKey && !event.metaKey)
    if (props.hotkey && chord && !event.altKey && (event.key === 'k' || event.key === 'K')) {
        event.preventDefault()
        emit('close')
    }
}

const focusInput = () => {
    nextTick(() => inputEl.value?.focus())
}

// Only when the embedder handed focus to the frame (it focuses the iframe on an open).
// Otherwise the visitor is busy on the site, and focusing here would take it from them.
const focusInputIfHandedFocus = () => {
    if (document.hasFocus()) focusInput()
}

// An iframe cannot size its embedder, so the palette measures its own content and
// asks the loader for that height — that's what makes the box hug a short answer
// instead of sitting at a fixed height with dead space under it. The loader clamps.
let lastReportedHeight = 0
const reportHeight = () => {
    if (!contentEl.value) return
    const root = contentEl.value.closest('.askai') as HTMLElement | null
    const body = bodyEl.value
    if (!root || !body) return
    // Fixed chrome (ask bar + footer), then the content's natural height plus the
    // scroll area's own padding — offsetHeight of the body is the CLAMPED height, so
    // it can't be used for the content itself.
    const chrome = root.offsetHeight - body.offsetHeight
    const style = getComputedStyle(body)
    const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
    const height = Math.ceil(chrome + padding + contentEl.value.getBoundingClientRect().height)
    // Ignore sub-pixel churn, which would otherwise ping-pong with the resize.
    if (Math.abs(height - lastReportedHeight) < 3) return
    lastReportedHeight = height
    if (!props.preview) postToHost({ type: 'WIDGET_RESIZE', height })
}

let contentObserver: ResizeObserver | null = null

// The pinned guide is chrome too: it comes and goes, and folds open and shut, without
// the content changing size, so it is watched on its own.
const observeTop = (el: HTMLElement | null, old?: HTMLElement | null) => {
    if (old) contentObserver?.unobserve(old)
    if (el) contentObserver?.observe(el)
    nextTick(() => reportHeight())
}
watch(topEl, (el, old) => observeTop(el, old))

// Keep the tail in view as an answer types itself out. Measures REVEALED length, so
// the scroll follows the typewriter rather than jumping once on arrival. A new page
// message or set of replies is new content at the tail too.
const revealedLength = computed(() =>
    turns.value.reduce((n, { message, index }) => n + props.displayText(index, message.message || '').length, 0)
)

watch(
    () => [turns.value.length, revealedLength.value, props.loading, props.pageMessage, props.pageReplies?.length] as const,
    () => nextTick(() => {
        if (bodyEl.value) bodyEl.value.scrollTop = bodyEl.value.scrollHeight
    })
)

// The confirmation bar is chrome outside the measured content, so the ResizeObserver
// never sees it come or go - the palette would be reported at the wrong height and
// clip it.
watch(() => props.newChatArmed, () => nextTick(() => reportHeight()))

// Focus only once the embedder actually shows the widget: the iframe is created
// eagerly at page load, so focusing on mount would steal it from the host page.
watch(() => props.active, (visible) => {
    if (visible) focusInputIfHandedFocus()
})

onMounted(() => {
    if (props.active) focusInputIfHandedFocus()
    // Not in the dashboard preview, where Esc and the chord belong to the dashboard.
    if (!props.preview) window.addEventListener('keydown', onKeydown)
    if (contentEl.value && typeof ResizeObserver !== 'undefined') {
        contentObserver = new ResizeObserver(() => reportHeight())
        contentObserver.observe(contentEl.value)
    }
    observeTop(topEl.value)
    reportHeight()
})

onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKeydown)
    contentObserver?.disconnect()
    contentObserver = null
})
</script>

<template>
    <div class="askai">
        <!-- Ask bar: stays at the top, follow-ups are typed here too. -->
        <div class="askai__bar">
            <svg class="askai__bar-icon" width="18" height="18" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 3l1.9 4.9L19 9.8l-4.9 1.9L12 17l-1.9-5.3L5 9.8l5.1-1.9L12 3z" />
            </svg>
            <input
                ref="inputEl"
                type="text"
                class="askai__input"
                :value="draft"
                :placeholder="placeholder"
                :disabled="!(typingEnabled ?? inputEnabled)"
                :aria-label="placeholder"
                autocomplete="off"
                spellcheck="false"
                @input="onInput"
                @keydown.enter.prevent="submit"
            >
            <button
                v-if="canStartNewChat"
                type="button"
                class="askai__new"
                :class="{ 'askai__new--armed': newChatArmed }"
                :disabled="startingNewChat"
                :title="PANEL_COPY.newChat"
                :aria-label="PANEL_COPY.newChat"
                :aria-expanded="newChatArmed"
                @click="emit('newChat')"
            >
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                    stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M12 20h9" />
                    <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5z" />
                </svg>
            </button>
            <button type="button" class="askai__close" :aria-label="PANEL_COPY.close" :title="PANEL_COPY.closeEsc" @click="emit('close')">
                <span class="askai__kbd">{{ PANEL_COPY.escKey }}</span>
            </button>
        </div>

        <NewChatConfirm
            v-if="newChatArmed && canStartNewChat"
            :busy="startingNewChat"
            :error="newChatError"
            @confirm="emit('confirmNewChat')"
            @cancel="emit('cancelNewChat')"
        />

        <!-- Pinned under the bar, outside the scroll area: answers scroll beneath it. -->
        <div v-if="$slots.top" ref="topEl" class="askai__top"><slot name="top" /></div>

        <div ref="bodyEl" class="askai__body">
          <!-- flow-root so child margins don't collapse out of this box: its measured
               height is what the palette asks the loader to size itself to. -->
          <div ref="contentEl" class="askai__content">
            <!-- Empty state. A blank panel is the one thing an answer surface must
                 never show: give people something to click. -->
            <template v-if="!hasConversation">
                <div class="askai__intro">
                    <h2 class="askai__title">{{ welcomeTitle || PANEL_COPY.askAgent(agentName) }}</h2>
                    <p v-if="welcomeSubtitle" class="askai__subtitle">{{ welcomeSubtitle }}</p>
                </div>
                <!-- Hidden once the visitor starts typing: picking a suggestion
                     replaces the draft, so offering both would discard their text. -->
                <AskAiChoices
                    v-if="suggestions.length && !draft.trim()"
                    :label="PANEL_COPY.suggested"
                    :choices="suggestions"
                    :disabled="!inputEnabled"
                    @pick="askSuggestion"
                />
            </template>

            <!-- Answers. Questions read as headings, answers as prose — a document,
                 not a back-and-forth of bubbles. -->
            <template v-else>
                <!-- Announced only once the reveal finishes: a live region on text that
                     mutates per character makes screen readers re-read the whole answer. -->
                <template v-for="{ message, index } in turns" :key="index">
                <div v-if="placedBefore(message)" class="askai__turn askai__answer askai__page" v-html="renderMarkdown(pageMessage || '')"></div>
                <div
                    class="askai__turn"
                    :class="{ 'askai__turn--picked': isPickedReply(message) }"
                    :aria-live="isStreaming(index) ? 'off' : 'polite'"
                >
                    <p v-if="isPickedReply(message)" class="askai__picked">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                            stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                            <path d="M4 5v7a4 4 0 0 0 4 4h12M15 11l5 5-5 5" />
                        </svg>
                        <span><span class="cm-visually-hidden">{{ PANEL_COPY.youChose }}</span>{{ message.message }}</span>
                    </p>
                    <p v-else-if="message.message_type === 'user'" class="askai__question">{{ message.message }}</p>
                    <p v-else-if="message.message_type === 'system'" class="askai__system">{{ serverText(message.message) }}</p>
                    <template v-else>
                        <!-- Revealed progressively while streaming, so an answer types
                             itself out here exactly as it does in the chat panel. -->
                        <div
                            class="askai__answer"
                            :class="{ 'askai__answer--streaming': isStreaming(index) }"
                            v-html="renderMarkdown(isStreaming(index) ? displayText(index, serverText(message.message || '')) : serverText(message.message || ''))"
                        ></div>
                        <div v-if="showCitations && !isStreaming(index) && message.sources && message.sources.length" class="askai__sources">
                            <span class="askai__label">{{ PANEL_COPY.sources }}</span>
                            <span
                                v-for="(source, sourceIndex) in uniqueCitations(message.sources)"
                                :key="sourceIndex"
                                class="askai__source"
                                :title="citationTooltip(source)"
                            >{{ citationLabel(source) }}</span>
                        </div>
                    </template>
                </div>
                <slot name="afterTurn" :index="index" />
                </template>
                <div v-if="pageMessageLast" class="askai__turn askai__answer askai__page" v-html="renderMarkdown(pageMessage || '')"></div>
                <AskAiChoices
                    v-if="followUps.length"
                    class="askai__follow-ups"
                    :aria-label="PANEL_COPY.followUpQuestions"
                    :choices="followUps"
                    :disabled="!inputEnabled"
                    @pick="askSuggestion"
                />
                <AskAiChoices
                    v-if="pageReplies?.length"
                    class="askai__follow-ups"
                    :aria-label="PANEL_COPY.suggestedReplies"
                    :choices="pageReplies"
                    :disabled="pageRepliesDisabled"
                    @pick="(_choice, index) => emit('pageReply', index)"
                />
                <slot name="tail" />
                <div v-if="loading" class="askai__thinking" role="status" aria-live="polite">
                    <span class="askai__dot"></span><span class="askai__dot"></span><span class="askai__dot"></span>
                    <span class="askai__thinking-text">{{ showCitations ? PANEL_COPY.searchingKnowledge : PANEL_COPY.thinking }}</span>
                </div>
            </template>
          </div>
        </div>

        <div class="askai__foot">
            <span v-if="disclaimer">{{ disclaimer }}</span>
            <a class="askai__brand" href="https://chattermate.chat" target="_blank" rel="noopener noreferrer">{{ PANEL_COPY.poweredBy }} {{ BRAND_NAME }}</a>
        </div>
    </div>
</template>

<style scoped>
/* Every colour is a --cm-* theme token, so light (Ask Anything) and dark (Aurora)
   both work. The accent is drawn as --cm-accent-ink, the custom accent_color darkened
   or lightened only as far as it needs to read on the panel. */
.askai {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
    background: var(--cm-card);
    color: var(--cm-text);
    font-family: var(--cm-body-font, inherit);
}

.askai__bar {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 14px 14px 14px 16px;
    border-bottom: 1px solid var(--cm-border);
    flex-shrink: 0;
}

.askai__bar-icon {
    color: var(--cm-accent-ink, var(--cm-accent));
    flex-shrink: 0;
}

.askai__input {
    flex: 1;
    min-width: 0;
    border: none;
    outline: none;
    background: transparent;
    color: var(--cm-text);
    font-size: 16px;
    font-family: inherit;
    padding: 2px 0;
}

.askai__input::placeholder { color: var(--cm-muted); }
.askai__input:disabled { opacity: 0.6; }

/* Icon-only, same weight as the Esc chip beside it — the bar is for asking, not a
   place for two competing labelled buttons. */
.askai__new {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 26px;
    border: 1px solid var(--cm-border);
    background: transparent;
    border-radius: 6px;
    cursor: pointer;
    color: var(--cm-muted);
    font-family: inherit;
    flex-shrink: 0;
    transition: color 0.15s ease, border-color 0.15s ease;
}


.askai__new:hover:not(:disabled) {
    color: var(--cm-text);
    border-color: var(--cm-accent-ink, var(--cm-accent));
}

.askai__new:disabled { opacity: 0.5; cursor: default; }

.askai__new--armed {
    color: var(--cm-text);
    border-color: var(--cm-accent-ink, var(--cm-accent));
}

.askai__close {
    border: 1px solid var(--cm-border);
    background: transparent;
    border-radius: 6px;
    padding: 3px 7px;
    cursor: pointer;
    color: var(--cm-muted);
    flex-shrink: 0;
    transition: color 0.15s ease, border-color 0.15s ease;
}

.askai__close:hover {
    color: var(--cm-text);
    border-color: var(--cm-accent-ink, var(--cm-accent));
}

.askai__kbd {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.02em;
    font-family: inherit;
}

.askai__body {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    /* Reserve the scrollbar gutter: without it, the bar appearing mid-answer narrows
       the text, re-wraps it taller, and the auto-grow measurement oscillates. */
    scrollbar-gutter: stable;
    padding: 18px 20px 22px;
}

.askai__content { display: flow-root; }

.askai__intro { margin-bottom: 18px; }

.askai__title {
    margin: 0 0 4px;
    font-size: 19px;
    font-weight: 600;
    letter-spacing: -0.01em;
}

.askai__subtitle {
    margin: 0;
    font-size: 14px;
    line-height: 1.5;
    color: var(--cm-muted);
}

.askai__label {
    display: block;
    margin: 0 0 8px;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--cm-muted);
}

.askai__turn + .askai__turn,
.askai-receipts + .askai__turn { margin-top: 20px; }
/* A tapped reply answers the step message just above it: keep the two together. */
.askai__turn + .askai__turn--picked { margin-top: 12px; }

.askai__picked {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    margin: 0;
    padding: 6px 12px 6px 10px;
    border: 1px solid var(--cm-border);
    border-radius: 999px;
    background: var(--cm-agent-bg);
    color: var(--cm-text);
    font-size: 13.5px;
    font-weight: 500;
    line-height: 1.3;
}
.askai__picked svg { color: var(--cm-muted); flex-shrink: 0; }
.cm-visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.askai__follow-ups { margin-top: 14px; }
.askai__top {
    flex-shrink: 0;
    padding: 14px 20px 0;
}

.askai__question {
    margin: 0 0 10px;
    font-size: 16px;
    font-weight: 600;
    line-height: 1.4;
    letter-spacing: -0.01em;
}

.askai__answer {
    font-size: 14.5px;
    line-height: 1.65;
    color: var(--cm-text);
    overflow-wrap: break-word;
}

/* Blinking caret rides the end of the last rendered block while text reveals. */
.askai__answer--streaming :deep(> :last-child)::after {
    content: '';
    display: inline-block;
    width: 6px;
    height: 1em;
    margin-left: 2px;
    vertical-align: -0.15em;
    background: var(--cm-accent-ink, var(--cm-accent));
    animation: askai-blink 1s steps(1) infinite;
}

@keyframes askai-blink {
    0%, 50% { opacity: 1; }
    51%, 100% { opacity: 0; }
}

.askai__answer :deep(p) { margin: 0 0 10px; }
.askai__answer :deep(p:last-child) { margin-bottom: 0; }
.askai__answer :deep(ul),
.askai__answer :deep(ol) { margin: 0 0 10px; padding-left: 20px; }
.askai__answer :deep(li) { margin-bottom: 4px; }
.askai__answer :deep(a) { color: var(--cm-accent-ink, var(--cm-accent)); }
.askai__answer :deep(code) {
    background: var(--cm-agent-bg);
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 0.9em;
}
.askai__answer :deep(pre) {
    background: var(--cm-agent-bg);
    padding: 12px;
    border-radius: 8px;
    overflow-x: auto;
}
.askai__answer :deep(pre code) { background: none; padding: 0; }
/* Wide tables scroll inside the answer instead of forcing a horizontal scrollbar on
   the whole body (which the height measurement doesn't account for). */
.askai__answer :deep(table) { display: block; max-width: 100%; overflow-x: auto; }

.askai__sources {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 12px;
}

.askai__sources .askai__label { margin: 0 2px 0 0; }

.askai__source {
    font-size: 12px;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--cm-border);
    color: var(--cm-muted);
    max-width: 220px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.askai__thinking {
    display: flex;
    align-items: center;
    gap: 5px;
    margin-top: 16px;
    color: var(--cm-muted);
    font-size: 13px;
}

.askai__thinking-text { margin-left: 4px; }

.askai__dot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: var(--cm-accent-ink, var(--cm-accent));
    animation: askai-pulse 1.4s ease-in-out infinite;
}

.askai__dot:nth-child(2) { animation-delay: 0.18s; }
.askai__dot:nth-child(3) { animation-delay: 0.36s; }

@keyframes askai-pulse {
    0%, 100% { opacity: 0.35; transform: translateY(0); }
    50% { opacity: 1; transform: translateY(-2px); }
}

@media (prefers-reduced-motion: reduce) {
    .askai__dot { animation: none; }
    .askai__answer--streaming :deep(> :last-child)::after { display: none; }
}

.askai__system {
    margin: 0;
    font-size: 13px;
    font-style: italic;
    color: var(--cm-muted);
}

.askai__foot {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-wrap: wrap;
    gap: 4px 10px;
    margin: 0;
    padding: 10px 16px 12px;
    border-top: 1px solid var(--cm-border);
    font-size: 11.5px;
    text-align: center;
    color: var(--cm-muted);
    flex-shrink: 0;
}

.askai__brand {
    color: inherit;
    text-decoration: none;
    opacity: 0.8;
}

.askai__brand:hover { text-decoration: underline; }

@media (max-width: 768px) {
    .askai__body { padding: 16px 16px 20px; }
    .askai__top { padding: 12px 16px 0; }
    /* 16px keeps iOS from zooming the page when the input takes focus. */
    .askai__input { font-size: 16px; }
}
</style>
