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

import type { Component } from 'vue'
import type { AgentCustomization } from '../../types/agent'
import type { WidgetMessage } from '../../types/widget'
import type { WidgetLanguageHook } from '../widget-language'

/**
 * A chat UI layer: what the panel draws beyond a reply's text (cards, commerce,
 * the email check). The build supplies at most one (ui-layer/index.ts), and it
 * replaces the built-in one whole. Whatever a layer leaves out, the reply's text
 * still says.
 *
 * Components get the panel's controller by inject(WIDGET_CTX), like the panel's own.
 */
export interface WidgetUiLayer {
    /** The layer's own kind for a message it draws whole (a reply of products), or undefined. */
    messageKind?(message: WidgetMessage): string | undefined
    /** The components for those kinds. Each gets `message` and `index` like the panel's own. */
    messageComponents?: Record<string, Component>
    /** A live reply's keys to keep on the message, as a restored one has them in its attributes. */
    replyKeys?: string[]
    /** Drawn under an AI answer's text, in order. Each gets `message` and `index`. */
    answerParts?: Component[]
    /** What shows an attached file of this type in place, above its link; undefined when the
     * link is enough. Gets `src` and `label` (the file's name). */
    attachmentPlayer?(contentType: string): Component | undefined
    /**
     * The empty chat's opening, in place of the greeting and the suggestions (recent
     * chats and the help center stay below it). Shown while showsStartScreen says so,
     * in a window as tall as its content (useContentHeight); an email the agent
     * collects is then asked for with the first message, not before.
     */
    startScreen?: Component
    /** Whether startScreen has something to show now. Reactive: read inside a computed. */
    showsStartScreen?(): boolean
    /** What the visitor's next message is about (a product they picked), sent and kept with it. */
    messageAbout?(): MessageAbout | null
    /** Drawn in the visitor's own message that says what it is about. Gets `about`. */
    aboutTag?: Component
    /** Drawn inside the message box, before its text (what the next message is about). */
    composerStart?: Component
    /** Drawn above the message box while the composer shows. */
    composerTop?: Component[]
    /** Drawn in the header before the minimize button, in the live widget and the preview. */
    headerParts?: Component[]
    /** Drawn over the whole panel (sheets, dialogs). */
    overlays?: Component[]
    /** Whether an overlay is open that the Ask AI palette has no room for: the chat panel shows instead. */
    needsPanel?(customization: Partial<AgentCustomization>): boolean
    /** The history screen's way to find the visitor's chats from other browsers. */
    historyOthers?: Component
    /** A message from the embedding page the layer handles. Whether it was handled. */
    hostMessage?(data: Record<string, unknown>): boolean
    /** Called once by a live widget (never the dashboard preview), for the layer's own socket traffic. */
    setup?(host: WidgetUiLayerHost): void
    /** The layer's part in the widget's language (widget-language.ts). */
    languages?: WidgetLanguageHook
}

/** What a message is about: one product of the store, or the store in general (message_about.py). */
export type MessageAbout =
    /** The title comes back from the server with a restored message; it never takes the widget's word for it. */
    | { kind: 'product'; handle: string; title?: string }
    | { kind: 'store' }

/** What a live widget gives its layer. */
export interface WidgetUiLayerHost {
    /** What the server's side of the layer sent with the page (reply_ui.page_data); empty when nothing. */
    pageData: Readonly<Record<string, unknown>>
    on: (event: string, listener: (...args: any[]) => void) => void
    emit: (event: string, data?: unknown) => void
    /** Send a message as the visitor (and show it), as a tapped reply does. A draft in the box stays. */
    sendAsVisitor: (text: string) => void
    /** The conversation the visitor is in; null between two, and before the first. */
    sessionId: () => string | null
    /** Ask the visitor whether to end this chat, as the header's New chat does. */
    requestNewChat: () => void
    /** Say something in the chat that was said on the page: it joins the conversation once
     * the visitor answers, as a message from the page does (ChatterMate.prompt). */
    showPageMessage: (text: string) => void
    /** Read the visitor's conversation list again (the history screen). */
    refreshHistory: () => void
    /** Who the layer's own requests to the API come from. */
    visitor: WidgetVisitor
    /** The server put something in this conversation: go to it when another one is on screen. */
    showConversation: (sessionId: string) => Promise<void>
}

export interface WidgetVisitor {
    widgetId: () => string
    /** The conversation token, once the visitor has one (an email may be asked first). */
    token: () => string | null
    /** The embedding page told us who they are. */
    identified: () => boolean
    /** Ask for a working token after the API refused this one. Whether there is one. */
    renew: () => Promise<boolean>
}

/** What the build's layer module exports: a layer, or null when the build has none. */
export type WidgetUiLayerModule = WidgetUiLayer | null

/**
 * The embed loader's side of a layer (the store's cart on the host page). Created
 * once per loader; told when the widget frame is ready and handed the frame's messages.
 */
export interface LoaderExtension {
    /** Methods it adds to `window.ChatterMate`, callable before the widget is ready. */
    api?: Record<string, (...args: any[]) => void>
    /** The widget frame is listening: say what the page offers. */
    announce(): void
    /** The visitor opened or closed the chat. */
    toggled?(open: boolean): void
    /** A message from the widget frame. Whether it was handled. */
    handleFrameMessage(data: Record<string, unknown>): boolean
    /** The widget is going away. */
    destroy(): void
}

/** A card by the launcher (loader/actionCard.js): something to say, and up to two buttons. */
export interface ActionCard {
    text: string
    note?: string
    buttons: { id: string; label: string; primary?: boolean }[]
    /** They rest until the card is shown again or hidden. */
    onButton(id: string): void
    /** The visitor closed it. Not called when the chat opens, or the card is hidden. */
    onClose(): void
}

/** What the loader gives its extension on the page. */
export interface LoaderExtensionHost {
    isOpen(): boolean
    /** Open the chat, once it is ready when it isn't yet. */
    open(): void
    /** False when it can't be shown: the chat is open, a reply waits to be read, or there is no launcher. */
    showCard(card: ActionCard): boolean
    hideCard(): void
    /** Raise an event for the page's ChatterMate.on() listeners. */
    emitEvent(name: string, payload?: unknown): void
}
