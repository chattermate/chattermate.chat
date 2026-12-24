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
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref, type EffectScope } from 'vue'
import { CONTENT_ATTRIBUTE, useContentHeight } from '@/composables/useContentHeight'

/** The window as tall as the panel's content: exact while the chat is empty, then only taller. */

const HEADER_AND_COMPOSER = 160

let resized: () => void
let scope: EffectScope
const post = vi.fn()
const heights = () => post.mock.calls.map(([message]) => message.height)

/** jsdom lays nothing out: give an element its box. */
const box = (el: HTMLElement, size: { top?: number; height: number }) => {
    Object.defineProperty(el, 'offsetHeight', { value: size.height, configurable: true })
    Object.defineProperty(el, 'offsetTop', { value: size.top ?? 60, configurable: true })
}
const element = (size: { top?: number; height: number }) => {
    const el = document.createElement('div')
    box(el, size)
    return el
}

function setUp({ opening = true, active = true } = {}) {
    const state = { active: ref(active), paused: ref(false), opening: ref(opening) }
    const body = element({ height: 512 })
    const panel = element({ top: 0, height: 512 + HEADER_AND_COMPOSER })
    scope = effectScope()
    scope.run(() => useContentHeight({ ...state, panel: ref(panel), body: ref(body), post }))
    const show = async (...parts: HTMLElement[]) => {
        body.replaceChildren(...parts)
        await Promise.resolve()
        resized()
        await nextTick()
    }
    return { ...state, body, show }
}

/** The conversation: fills the body, its own content taller or shorter. */
const conversation = (contentHeight: number, shown = 512) => {
    const list = element({ height: shown })
    const content = element({ height: contentHeight })
    content.setAttribute(CONTENT_ATTRIBUTE, '')
    list.appendChild(content)
    return list
}

beforeEach(() => {
    post.mockReset()
    resized = () => {}
    vi.stubGlobal('ResizeObserver', class {
        constructor(run: () => void) { resized = run }
        observe() {}
        disconnect() {}
    })
})
afterEach(() => {
    scope.stop()
    vi.unstubAllGlobals()
})

describe('useContentHeight', () => {
    it('asks for the header, the composer and what the opening takes, both ways', async () => {
        const { show } = setUp()
        await show(element({ height: 310 }))
        await show(element({ height: 270 }))
        expect(heights()).toEqual([470, 430])
    })

    it('counts everything in the body, the first part\'s margin too', async () => {
        const { show } = setUp()
        await show(element({ top: 72, height: 100 }), element({ top: 172, height: 300 }))
        expect(heights()).toEqual([160 + 12 + 100 + 300])
    })

    it('measures the same while the body moves, when offsets are from the body itself', async () => {
        const { show, body } = setUp()
        const opening = element({ top: 0, height: 310 })
        Object.defineProperty(opening, 'offsetParent', { value: body })
        await show(opening)
        expect(heights()).toEqual([470])
    })

    it('never gets smaller in a conversation, and grows with it', async () => {
        const { show, opening } = setUp()
        await show(element({ height: 310 }))
        opening.value = false
        await show(conversation(120, 310))
        expect(heights()).toEqual([470])
        await show(conversation(420, 310))
        expect(heights()).toEqual([470, 580])
        // A new chat starts at its own size again
        opening.value = true
        await show(element({ height: 310 }))
        expect(heights()).toEqual([470, 580, 470])
    })

    it('ignores a change too small to see', async () => {
        const { show } = setUp()
        await show(element({ height: 310 }))
        await show(element({ height: 312 }))
        expect(heights()).toEqual([470])
    })

    it('measures nothing while the window is expanded, and keeps its size for after', async () => {
        const { show, paused, opening } = setUp()
        await show(element({ height: 410 }))
        opening.value = false
        paused.value = true
        await show(conversation(900))
        expect(heights()).toEqual([570])
        await show(conversation(200, 410))
        paused.value = false
        await nextTick()
        await nextTick()
        expect(heights()).toEqual([570])
    })

    it('gives the usual height back when it stops, once', async () => {
        const { show, active } = setUp()
        await show(element({ height: 310 }))
        active.value = false
        await nextTick()
        resized()
        expect(heights()).toEqual([470, null])
    })

    it('asks for nothing, and watches nothing, while it is off', async () => {
        vi.stubGlobal('ResizeObserver', undefined)
        const { show } = setUp({ active: false })
        await show(element({ height: 310 }))
        expect(post).not.toHaveBeenCalled()
    })
})
