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
import { usePhoneSheet } from '@/composables/usePhoneSheet'

/** When the chat on a phone is a sheet, and when it takes the whole screen. */
describe('usePhoneSheet', () => {
    const state = { offered: ref(true), opening: ref(true), visible: ref(true) }
    let scope: EffectScope
    let sheet: ReturnType<typeof usePhoneSheet>
    const focus = (tag: string) => sheet.noteFocus({ target: document.createElement(tag) } as unknown as FocusEvent)

    beforeEach(() => {
        vi.useFakeTimers()
        state.offered.value = state.opening.value = state.visible.value = true
        scope = effectScope()
        scope.run(() => { sheet = usePhoneSheet(state) })
    })
    afterEach(() => {
        scope.stop()
        vi.useRealTimers()
    })

    it('is one while the page offers it and there is no conversation', () => {
        expect(sheet.isSheet.value).toBe(true)
        state.opening.value = false
        expect(sheet.isSheet.value).toBe(false)
        state.opening.value = true
        state.offered.value = false
        expect(sheet.isSheet.value).toBe(false)
    })

    it('takes the whole screen for writing, not for a tap on a button', () => {
        focus('button')
        expect(sheet.isSheet.value).toBe(true)
        focus('textarea')
        expect(sheet.isSheet.value).toBe(false)
    })

    it('is a sheet again only once it has closed', async () => {
        focus('textarea')
        state.visible.value = false
        await nextTick()
        expect(sheet.isSheet.value).toBe(false)
        // Opened again before it had gone
        state.visible.value = true
        await nextTick()
        vi.advanceTimersByTime(1000)
        expect(sheet.isSheet.value).toBe(false)
        state.visible.value = false
        await nextTick()
        vi.advanceTimersByTime(1000)
        expect(sheet.isSheet.value).toBe(true)
    })
})
