/*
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

/**
 * Every visitor-facing string the widget writes itself, in English. A language
 * pack (widget-language.ts) swaps these for its own words, so each is read where
 * it is drawn, never copied into a constant at load. What the merchant wrote
 * (welcome text, form labels, quick actions) is theirs and is never in here.
 */

import { reactive } from 'vue'
import { compileCopy, type Compiled, type CopyOverrides } from './copy-format'
import { PRESENCE_TEXT, type PresenceWording } from '../utils/widgetPresence'
import { AI_DISCLAIMER_TEXT } from '../utils/aiDisclaimer'
import { SECRET_WARNING } from '../utils/secretGuard'
import {
    NEW_CHAT_CANCEL_ACTION, NEW_CHAT_CONFIRM_ACTION, NEW_CHAT_CONFIRM_QUESTION, NEW_CHAT_FAILED_TEXT, NEW_CHAT_LABEL,
} from './new-chat'

/** The header's status line, by who answers. Human and away keep the classic, honest wording.
 * The AI is not named here or on answers: the footer's disclaimer says it once. */
export const ENGLISH_PRESENCE_TEXT: PresenceWording = {
    ...PRESENCE_TEXT,
    ai: 'Replies instantly',
}

const ENGLISH_PANEL_COPY = {
    /** The header status while a reply is being worked on. */
    working: 'Working on it…',
    minimize: 'Minimize chat',
    expand: 'Expand chat',
    collapse: 'Make chat smaller',
    /** Takes the visitor down to replies that arrived while they read further up. */
    newMessages: 'New messages',
    /** The message log's accessible name (the e2e page object finds it by this). */
    messages: 'Messages',
    /** The typing indicator's accessible name (the e2e page object finds it by this). */
    replying: 'Agent is replying',
    /** The composer's accessible name. */
    message: 'Message',
    send: 'Send message',
    /** Shows the reply in full at once (server-side stop comes with plan 2.5). */
    stop: 'Stop',
    attach: 'Attach a file',
    /** While picked files upload. Same text as classic. */
    uploading: 'Uploading files...',
    /** The footer link: "Powered by ChatterMate" (its accessible name). */
    poweredBy: 'Powered by',
    removeFile: 'Remove {name}',
    /** The label row above an answer when the agent has no name (answerLabel). */
    assistant: 'Assistant',
    sources: 'Sources',
    /** The start state: greeting and headline when the agent set none (welcome_title / _subtitle). */
    welcomeTitle: 'Hi there',
    welcomeSubtitle: 'How can we help?',
    /** The suggestion rows' accessible name (quick_actions). */
    suggestions: 'Suggestions',
    suggestedForPage: 'Suggested for this page',
    popularQuestions: 'Popular questions',
    /** Why the suggestions rest while a typed message waits for the email. */
    suggestionsHeld: 'Your typed message is waiting for your email. Send it first or clear it to pick a suggestion.',
    /** The inline email card. Placeholder and button text as classic (the e2e page object uses them). */
    emailTitle: 'Before we start',
    emailText: "Enter your email and we'll continue the chat.",
    emailPlaceholder: 'you@example.com',
    emailLabel: 'Email',
    emailContinue: 'Continue to chat',
    emailWait: 'Please wait…',
    /** Shown on the card while a message waits for the email. */
    emailHeld: 'Your message is ready. It sends as soon as your email is in.',
    /** Connection and widget states. Same text as classic. */
    initializing: 'Initializing chat...',
    connecting: 'Connecting to chat service...',
    connectionFailed: 'Connection failed.',
    reconnect: 'Click here to reconnect',
    unavailableTitle: 'Chat Unavailable',
    unavailableText: 'This chat widget is not currently configured. Please contact the website administrator to enable chat support.',
    authErrorTitle: 'Authentication Error',
    refresh: 'Refresh Page',
    closeChat: 'Close chat',
    /** The end of a workflow conversation. Same text as classic. */
    chatEnded: 'This chat has ended.',
    startNewConversation: 'Click here to start a new conversation',
    continueLabel: 'Continue',
    /** The end-of-chat rating card (plan G4). "Submit Rating" and "N out of 5" as classic (e2e). */
    ratingTitle: 'Sorted. How did we do?',
    ratingPrompt: 'Rate the chat session that you had with {name}',
    ourAgent: 'our agent',
    ratingOption: '{n} out of 5',
    ratingLow: 'Not good',
    ratingHigh: 'Excellent',
    ratingFeedbackLabel: 'Your feedback (optional)',
    ratingFeedbackPlaceholder: 'Please share your feedback (optional)',
    ratingSubmit: 'Submit Rating',
    ratingSubmitting: 'Submitting...',
    ratingThanks: 'Thank you for your rating!',
    /** Workflow forms and questions. Same text as classic. */
    submit: 'Submit',
    submitting: 'Submitting...',
    selectPlaceholder: 'Select an option',
    /** Read out when a form is refused: what to fix. */
    formErrors: { one: 'Please fix 1 field: {errors}', other: 'Please fix {n} fields: {errors}' },
    yourAnswer: 'Your input',
    answerPlaceholder: 'Type your message here...',
    /** Your conversations (plan phase 5). */
    history: 'Your conversations',
    historyCount: { one: '1 conversation', other: '{n} conversations' },
    openHistory: 'Your conversations',
    back: 'Back',
    newChatFromHistory: 'Start a new chat',
    searchConversations: 'Search your conversations',
    searchCapped: 'Searched your 200 most recent conversations.',
    noConversations: 'No conversations yet.',
    noMatches: 'Nothing found for "{query}".',
    askInNewChat: 'Ask about "{query}" in a new chat',
    recent: 'Recent',
    allConversations: 'All conversations',
    groupOpen: 'Open',
    groupToday: 'Today',
    groupWeek: 'This week',
    groupMonth: 'This month',
    youPrefix: 'You: ',
    resolvedBy: 'With {name}',
    continueConversation: 'Continue this conversation',
    backToChat: 'Back to the chat',
    loadingConversation: 'Loading…',
    earlierMessages: 'Show earlier messages',
    continueFailed: "Couldn't continue that conversation. Please try again.",
    /** Chats from the visitor's other browsers, after an email check from the history screen. */
    otherDevices: 'Chatted with us on another device?',
    otherDevicesShown: 'Including chats confirmed with {email}',
    /** Files on messages and in the composer, and the image preview. */
    stagedFiles: 'Files to send',
    previewImage: 'Preview {name}',
    opensInNewTab: '(opens in a new tab)',
    /** Answers (plan phase 2): source numbers, actions, follow-ups and handover. */
    sourceNumber: 'source {n}',
    sourceChip: 'Source {n}: {label}',
    answerActions: 'Answer actions',
    copyAnswer: 'Copy answer',
    copied: 'Copied',
    helpful: 'Helpful',
    notHelpful: 'Not helpful',
    followUps: 'Ask next',
    handoverConnecting: 'Connecting you to the team',
    handoverOffline: 'Our team will get back to you',
    /** The start-state row that opens the org's public help center. */
    helpCenter: 'Browse the help center',
    /** What the header's TEST pill means: a workspace for trying things out, not the live one. */
    testWorkspace: 'Test workspace',
    imagePreview: 'Image preview',
    closePreview: 'Close preview',
    /** The footer's AI note and the composer's refusal (shared with the dashboard's settings text). */
    aiDisclaimer: AI_DISCLAIMER_TEXT,
    secretWarning: SECRET_WARNING,
    /** "New chat" in the header and the Ask AI bar (new-chat.ts). */
    newChat: NEW_CHAT_LABEL,
    newChatQuestion: NEW_CHAT_CONFIRM_QUESTION,
    newChatConfirm: NEW_CHAT_CONFIRM_ACTION,
    newChatCancel: NEW_CHAT_CANCEL_ACTION,
    newChatFailed: NEW_CHAT_FAILED_TEXT,
    /** The composer's hint while connecting, and once ready (Ask AI styles, then the chat). */
    placeholderConnecting: 'Connecting...',
    placeholderAsk: 'Ask me anything...',
    placeholderType: 'Type a message...',
    /** A teammate took the chat over (the divider in the thread). */
    joined: '{name} joined the conversation',
    feedbackThanks: 'Thank you for your feedback!',
    /** The Ask AI palette (ASK_ANYTHING, AURORA). */
    askAgent: 'Ask {name}',
    askAiSubtitle: 'Ask a question — {name} answers from what it knows.',
    theAssistant: 'the assistant',
    close: 'Close',
    closeEsc: 'Close (Esc)',
    escKey: 'Esc',
    suggested: 'Suggested',
    youChose: 'You chose: ',
    followUpQuestions: 'Follow-up questions',
    suggestedReplies: 'Suggested replies',
    searchingKnowledge: 'Searching the knowledge base',
    thinking: 'Thinking',
    /** A workflow's start screen button when the agent wrote none. */
    startChat: 'Start Chat',
    /** The email gate and the forms. */
    emailRequired: 'Please enter your email address.',
    emailInvalid: 'Please enter a valid email address.',
    genericError: 'Something went wrong. Please try again.',
    fieldRequired: '{label} is required',
    fieldEmail: 'Please enter a valid email address',
    fieldPhone: 'Please enter a valid phone number',
    fieldMinLength: '{label} must be at least {n} characters',
    fieldMaxLength: '{label} must not exceed {n} characters',
    fieldNumber: '{label} must be a valid number',
    fieldMin: '{label} must be at least {n}',
    fieldMax: '{label} must not exceed {n}',
    /** Picking files to send. */
    filesMax: 'Maximum {max} files allowed per message',
    filesLeft: 'Only {left} more file(s) can be uploaded. Maximum {max} files per message.',
    fileChosen: 'File "{name}" is already selected',
    imageTooLarge: 'File "{name}" is too large. Maximum size for images is {mb}MB',
    documentTooLarge: 'File "{name}" is too large. Maximum size for documents is {mb}MB',
    fileTooLarge: 'File "{name}" is too large. Maximum size is {mb}MB',
    fileNotAllowed: 'File "{name}" can\'t be sent. This type of file isn\'t supported',
    fileNotUploaded: 'File "{name}" could not be uploaded. Please try again',
    /** A large file being uploaded: its progress bar's name. */
    uploadingFile: 'Uploading {name}',
    fileUnits: ['Bytes', 'KB', 'MB', 'GB'],
    /** Connection and sign-in failures the widget states itself. */
    connectFailed: 'Unable to connect. Please try again later.',
    authFailed: 'Authentication failed. Please refresh the page.',
    sendFailed: 'Unable to send message. Please try again.',
    serviceUnavailable: 'Chat service is currently unavailable.',
    authNotConfigured: 'Widget authentication not configured. Please contact the website administrator.',
    widgetIdMissing: 'Widget ID is not available. Please refresh and try again.',
    tokenInvalid: 'Authentication required. Your token has expired or is invalid. Please refresh the page.',
    statusError: 'Error: {status}',
    statusErrorRetry: 'Error: {status}. Please try again.',
    unexpectedError: 'An unexpected error occurred. Please try again.',
    chatUnavailableNow: 'Chat is unavailable right now.',
    /** Sources without a readable name, by type. */
    knowledgeBase: 'Knowledge base',
    sourceTypes: {} as Readonly<Record<string, string>>,
    /** How long ago a past conversation moved. */
    agoNow: 'now',
    agoMinutes: '{n}m',
    agoHours: '{n}h',
    yesterday: 'Yesterday',
    /** In-app actions: the confirm card and the receipt under the answer (action labels are the merchant's). */
    actionQuestion: '{label}?',
    actionCurrent: 'Current',
    actionNew: 'New',
    actionDecline: 'Not now',
    actionChangeTo: 'Change to {value}',
    actionChangeIt: 'Change it',
    actionKeep: 'Keep {value}',
    actionKeepCurrent: 'Keep current',
    receiptChanged: '{label}: {before} → {after}',
    receiptDone: '{label}: done',
    receiptKept: 'Kept {value}',
    receiptNotDone: '{label}: not done',
    receiptTimeout: "{label}: the page didn't respond",
    receiptUnanswered: '{label}: not done, no answer',
    receiptFailed: '{label}: {error}',
    receiptFailedDefault: "it didn't work",
    receiptDoneSr: 'Done:',
    receiptFailedSr: 'Failed:',
    receiptSkippedSr: 'Skipped:',
    /** A journey (guide) above the composer: its name and steps are the merchant's. */
    guide: 'Guide: {name}',
    guideDone: 'Done',
    guideProgress: '{done} of {count}',
    guideProgressDone: '{done} of {count} done',
    stepDone: '(done)',
    skipStep: 'Skip this step',
    endGuide: 'End guide',
    /** A teammate's message they changed after sending. */
    edited: 'Edited',
} as const

/** What the panel draws right now: English until a language pack swaps it (widget-language.ts). */
/** The brand in "Powered by": never translated, and shown on every plan. */
export const BRAND_NAME = 'ChatterMate'

export const PANEL_COPY = reactive(compileCopy(ENGLISH_PANEL_COPY))
export const PANEL_PRESENCE_TEXT: PresenceWording = reactive({ ...ENGLISH_PRESENCE_TEXT })

export type PanelCopy = Compiled<typeof ENGLISH_PANEL_COPY>

/** The panel in `overrides`' words (null: English). A key a pack leaves out keeps English. */
export function applyPanelCopy(panel: CopyOverrides | null, presence: CopyOverrides | null, locale: string): void {
    Object.assign(PANEL_COPY, compileCopy(ENGLISH_PANEL_COPY, panel, locale))
    Object.assign(PANEL_PRESENCE_TEXT, compileCopy(ENGLISH_PRESENCE_TEXT as unknown as Record<string, string>, presence, locale))
}

/** The answer's label row: the agent's own name, as the merchant wrote it. */
export const answerLabel = (agent: string): string => agent.trim() || PANEL_COPY.assistant

export { ENGLISH_PANEL_COPY }

/**
 * The dashboard preview's sample conversation (usePreviewController): a question,
 * an answer citing its sources, and the in-app action it took.
 */
export const ENGLISH_PREVIEW_SAMPLE_COPY = {
    question: 'Do you offer free returns?',
    answer: 'Yes, returns are free for 30 days. Start one from your order page and we will email you a prepaid label.',
    sources: [
        { name: 'Returns policy', type: 'url' },
        { name: 'Shipping FAQ', type: 'file' },
    ],
    receipt: 'Opened your order page',
    /** What the visitor might ask next. */
    followUps: ['How long does a refund take?', 'Can I exchange instead?'],
}

export type PreviewSampleCopy = typeof ENGLISH_PREVIEW_SAMPLE_COPY
export const PREVIEW_SAMPLE_COPY: PreviewSampleCopy = reactive(structuredClone(ENGLISH_PREVIEW_SAMPLE_COPY))

const sampleText = (value: unknown, english: string) => (typeof value === 'string' && value ? value : english)

/** The dashboard preview's sample in the pack's words (its sources' names included). */
export function applyPreviewSampleCopy(sample: CopyOverrides | null): void {
    const en = ENGLISH_PREVIEW_SAMPLE_COPY
    const names = Array.isArray(sample?.sourceNames) ? sample!.sourceNames : []
    const followUps = Array.isArray(sample?.followUps) ? sample!.followUps : []
    Object.assign(PREVIEW_SAMPLE_COPY, {
        question: sampleText(sample?.question, en.question),
        answer: sampleText(sample?.answer, en.answer),
        receipt: sampleText(sample?.receipt, en.receipt),
        sources: en.sources.map((source, i) => ({ ...source, name: sampleText(names[i], source.name) })),
        followUps: en.followUps.map((text, i) => sampleText(followUps[i], text)),
    })
}
