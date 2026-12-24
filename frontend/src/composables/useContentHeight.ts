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

import { nextTick, onScopeDispose, watch, type Ref } from 'vue'

/**
 * Asks the embed loader for a window as tall as what the panel shows, for a chat
 * UI layer's own opening (ui-layer, startScreen). A frame can't size itself on the
 * page, so the panel measures and the loader decides: it clamps the height, and
 * ignores it where the size is set some other way (WIDGET_CONTENT_HEIGHT).
 *
 * The opening is exactly as tall as its content. Once there is a conversation the
 * window only grows, so an answer never makes it jump smaller.
 */

/** Marks the full-height content of a part that scrolls by itself (the conversation). */
export const CONTENT_ATTRIBUTE = 'data-cm-content'
/** Sub-pixel changes are not worth a resize (and could answer each other forever). */
const MIN_CHANGE_PX = 3

export interface ContentHeightOptions {
    /** The window follows its content now; otherwise it has its usual height. */
    active: Readonly<Ref<boolean>>
    /** The window is at another size for now (expanded): keep what was asked. */
    paused: Readonly<Ref<boolean>>
    /** The chat is empty, so the window may get smaller again. */
    opening: Readonly<Ref<boolean>>
    /** The whole panel, and the part of it that stretches between header and composer. */
    panel: Readonly<Ref<HTMLElement | null>>
    body: Readonly<Ref<HTMLElement | null>>
    post: (message: Record<string, unknown>) => void
}

const contentOf = (part: HTMLElement): HTMLElement =>
    part.querySelector<HTMLElement>(`[${CONTENT_ATTRIBUTE}]`) ?? part

const partsOf = (body: HTMLElement) => Array.from(body.children) as HTMLElement[]

/** How tall the body's parts are together, however much of them fits. */
function naturalHeight(body: HTMLElement): number {
    const parts = partsOf(body)
    if (!parts.length) return 0
    const last = parts[parts.length - 1]
    // Offsets, not client rects: the parts' own enter motion scales the latter. From the
    // body's own top, so the first part's margin counts. The body is what the offsets are
    // from while it moves (the opening motion's transform makes it so), else the panel.
    const bodyTop = last.offsetParent === body ? 0 : body.offsetTop
    const span = last.offsetTop + last.offsetHeight - bodyTop
    return parts.reduce((height, part) => height + contentOf(part).offsetHeight - part.offsetHeight, span)
}

export function useContentHeight({ active, paused, opening, panel, body, post }: ContentHeightOptions) {
    // The height last asked for; 0 while the window has its usual one
    let asked = 0
    // Only while the window follows its content
    let sizes: ResizeObserver | null = null
    let parts: MutationObserver | null = null

    const report = () => {
        if (!active.value || paused.value || !panel.value || !body.value) return
        const chrome = panel.value.offsetHeight - body.value.offsetHeight
        const wanted = Math.ceil(chrome + naturalHeight(body.value))
        const height = opening.value ? wanted : Math.max(asked, wanted)
        if (Math.abs(height - asked) < MIN_CHANGE_PX) return
        asked = height
        post({ type: 'WIDGET_CONTENT_HEIGHT', height })
    }

    const stop = () => {
        parts?.disconnect()
        sizes?.disconnect()
        parts = sizes = null
    }

    const follow = (el: HTMLElement) => {
        const observer = sizes = new ResizeObserver(report)
        const observeParts = () => {
            observer.disconnect()
            observer.observe(el)
            partsOf(el).forEach(part => observer.observe(contentOf(part)))
        }
        // The parts themselves come and go (the opening, the conversation, the email card)
        parts = new MutationObserver(observeParts)
        parts.observe(el, { childList: true })
        observeParts()
    }

    watch([active, body], ([on, el]) => {
        stop()
        if (on && el) follow(el)
        if (on || !asked) return
        asked = 0
        post({ type: 'WIDGET_CONTENT_HEIGHT', height: null })
    }, { immediate: true, flush: 'post' })
    watch([opening, paused], () => { void nextTick(report) })

    onScopeDispose(stop)
}
