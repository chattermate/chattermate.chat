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

/// <reference path="./virtual-modules.d.ts" />

/**
 * The panel's chat UI layer, when the build has one (scripts/widget-ext.ts
 * resolves `virtual:cm-widget-ext`). Without one every reply is its text.
 */

import installed from 'virtual:cm-widget-ext'
import type { MessageAbout, WidgetUiLayer, WidgetUiLayerHost } from './types'
import type { AgentCustomization } from '../../types/agent'
import type { WidgetMessage } from '../../types/widget'
import { registerLayerLanguage } from '../widget-language'

export type { MessageAbout, WidgetUiLayer, WidgetUiLayerHost } from './types'

const NO_LAYER: WidgetUiLayer = {}

export const uiLayer: WidgetUiLayer = installed ?? NO_LAYER

// The layer's words follow the widget's language
registerLayerLanguage(uiLayer.languages)

/** The layer's component for a message it draws whole, or undefined. */
export function layerComponentFor(message: WidgetMessage) {
    const kind = uiLayer.messageKind?.(message)
    return kind ? uiLayer.messageComponents?.[kind] : undefined
}

/** Starts the layer's own socket traffic, for a live widget. A failing layer leaves the panel as text. */
export function setupLayer(host: WidgetUiLayerHost): void {
    try {
        uiLayer.setup?.(host)
    } catch (error) {
        console.error('Chat UI layer failed to start', error)
    }
}

/** Whether the layer has something open that only the chat panel can show. */
export const layerNeedsPanel = (customization: Partial<AgentCustomization>): boolean =>
    uiLayer.needsPanel?.(customization) === true

/** Whether the layer opens the empty chat itself. A failing layer leaves the panel's own start state. */
export function layerOpensChat(): boolean {
    if (!uiLayer.startScreen) return false
    try {
        return uiLayer.showsStartScreen?.() === true
    } catch (error) {
        console.error('Chat UI layer failed to open the chat', error)
        return false
    }
}

/** What the visitor's next message is about, as the message's `about`; nothing when the layer doesn't say. */
export function layerMessageAbout(): { about?: MessageAbout } {
    try {
        const about = uiLayer.messageAbout?.()
        return about ? { about } : {}
    } catch (error) {
        console.error('Chat UI layer failed to say what a message is about', error)
        return {}
    }
}

/** Hands a message from the embedding page to the layer. Whether it took it. */
export function layerHostMessage(data: Record<string, unknown>): boolean {
    return uiLayer.hostMessage?.(data) === true
}
