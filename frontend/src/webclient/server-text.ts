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
 * The fixed English texts the server sends the widget: notices in the thread, the
 * contact form's defaults, default suggestions and error banners. The server keeps
 * writing English (the team reads the same conversation in the inbox); the widget
 * shows a language pack's words for the ones it knows, by their English text.
 *
 * Each must match the server's text exactly, `{name}` standing for a value
 * (backend/tests/test_widget_server_text.py checks the two stay in step).
 */
export const ENGLISH_SERVER_TEXT = {
    offline: "We're offline right now. Leave a message and our team will reply as soon as we're back.",
    queuedForHuman: "I'm passing this to a member of our team. Someone will reply here shortly.",
    humanOnlyAck: 'Thanks for your message. Someone from our team will reply here shortly.',
    aiOff: 'Thanks for your message. Our team will reply here as soon as they can.',
    aiOffAway: "Our team is away right now. They'll reply here when they're back.",
    formReceived: "Thanks, we've got that.",
    backToAi: "You're chatting with our AI assistant again.",
    closing: 'Thank you for contacting us.',
    closingRate: 'Thank you for contacting us. Do you mind rating our service?',
    dailyLimit: "You've reached today's message limit for this chat. Please try again tomorrow.",
    tooFast: "You're sending messages quickly. Please wait a moment and try again.",
    transferConnect: 'Let me connect you with someone from our team.',
    transferFollowUp: 'Our team will get back to you shortly.',
    transferBusy: "All our team members are busy right now, but your request is important to us. I've already notified them, and someone will be with you as soon as possible.",
    transferUnable: "I apologize, but I'm unable to transfer the chat at this time.",
    workflowHandover: 'Transferring you to a human agent. Please wait...',
    workflowError: 'Sorry, I encountered an error processing your request.',
    workflowTrouble: "I apologize, but I'm having trouble processing your request right now.",
    workflowVisiting: 'Thank you for visiting!',
    workflowThanks: 'Thank you for using our service!',
    blocked: "I can't process that message. If you have a question I can help with, just ask it in plain words.",
    leaked: "I can't share details about how I'm set up. Is there something else I can help you with?",
    notCaught: "I'm sorry, I didn't quite catch that. Could you rephrase or give me a bit more detail?",
    turnFailed: 'I apologize, but I encountered an error, please try again later.',
    appUnfinished: "I couldn't finish that in the app. Please try again.",
    contactThanks: 'Thanks — a teammate will follow up.',
    contactThanksHere: 'Thanks — a teammate will follow up here.',
    contactThanksAt: 'Thanks — a teammate will follow up at {email}.',
    /** The contact form at a handover and after an Offline reply. */
    handoffFormTitle: 'Before we connect you to a teammate',
    handoffFormText: 'Share your details so we can follow up.',
    offlineFormTitle: 'Leave your email',
    offlineFormText: "We'll reply here and by email when we're back.",
    formEmail: 'Email',
    formEmailPlaceholder: 'you@example.com',
    formName: 'Name',
    formNamePlaceholder: 'Your name',
    /** Default suggestions on a store's product, cart and orders pages. */
    inStock: 'Is this in stock?',
    sizes: 'What sizes does it come in?',
    shipping: 'How long does shipping take?',
    returns: 'What is your returns policy?',
    whereOrder: "Where's my order?",
    /** A past conversation with no title yet. */
    conversation: 'Conversation',
    /** Error banners. Any other server error shows as the pack's genericError. */
    conversationGone: 'This conversation has ended. Please send your message again.',
    unsafe: 'Your message contains unsafe content and cannot be sent.',
    attachmentsOff: 'Attachments are not allowed for this agent',
    attachmentsHuman: 'Attachments are only available when the chat is handed over to a human agent',
    stillWaiting: 'Still waiting for the app to finish the last step.',
    uploadFailed: 'Failed to upload file: {filename}',
    notAvailable: 'That conversation is not available.',
    invalidEmail: 'Please enter a valid email address',
}

export type ServerTextKey = keyof typeof ENGLISH_SERVER_TEXT
export type ServerTextCopy = Record<ServerTextKey, string>

const PLACEHOLDER = /\{(\w+)\}/g
const escapeRegExp = (text: string) => text.replace(/[.*+?^$()|[\]\\]/g, '\\$&')

interface Matcher {
    key: ServerTextKey
    pattern: RegExp
    names: string[]
}

/** One matcher per English text: exact, with each `{name}` taking any value. */
const MATCHERS: Matcher[] = (Object.keys(ENGLISH_SERVER_TEXT) as ServerTextKey[]).map(key => {
    const template = ENGLISH_SERVER_TEXT[key]
    const names = [...template.matchAll(PLACEHOLDER)].map(m => m[1])
    const source = template.split(PLACEHOLDER).map((part, i) => (i % 2 ? '(.+?)' : escapeRegExp(part))).join('')
    return { key, pattern: new RegExp(`^${source}$`), names }
})

/** `text` in the pack's words when it is one of the server's texts, else null. */
export function matchServerText(text: string, pack: ServerTextCopy): string | null {
    const trimmed = text.trim()
    for (const { key, pattern, names } of MATCHERS) {
        const found = pattern.exec(trimmed)
        if (!found) continue
        const values = Object.fromEntries(names.map((name, i) => [name, found[i + 1]]))
        return pack[key].replace(PLACEHOLDER, (whole, name: string) => values[name] ?? whole)
    }
    return null
}
