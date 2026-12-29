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

import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'

/**
 * Whether the chat is a sheet at the bottom of a phone's screen (loader/layerSheet.js):
 * while a chat UI layer opens it, until the visitor starts to write or there is a
 * conversation. A keyboard needs the full screen, which the chat then keeps until it
 * is closed: going back and forth would move what they are about to tap.
 */

/** The loader's closing motion is over by then: nobody sees the size change. */
const CLOSED_MS = 400

export interface PhoneSheetOptions {
    /** The page can show the chat so, and has something to show in it. */
    offered: Readonly<Ref<boolean>>
    /** There is nothing in the conversation yet. */
    opening: Readonly<Ref<boolean>>
    /** The page has the chat open. */
    visible: Readonly<Ref<boolean>>
}

export function usePhoneSheet({ offered, opening, visible }: PhoneSheetOptions) {
    const writing = ref(false)
    const isSheet = computed(() => offered.value && opening.value && !writing.value)

    /** Focus moved in the panel. */
    const noteFocus = (event: FocusEvent) => {
        if (event.target instanceof HTMLElement && event.target.matches('input, textarea')) writing.value = true
    }

    let timer: ReturnType<typeof setTimeout> | undefined
    watch(visible, (open) => {
        clearTimeout(timer)
        if (!open) timer = setTimeout(() => { writing.value = false }, CLOSED_MS)
    })
    onScopeDispose(() => clearTimeout(timer))

    return { isSheet, noteFocus }
}
