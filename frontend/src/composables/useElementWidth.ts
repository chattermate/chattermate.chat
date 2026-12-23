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

import { onBeforeUnmount, ref, watch, type Ref } from 'vue'

/**
 * The content width of `target`, kept current as it resizes, or null while it isn't
 * on the page (or the browser has no ResizeObserver). Follows the element when the
 * ref moves to another one, as a v-if'd element does.
 */
export function useElementWidth(target: Ref<HTMLElement | null>): Ref<number | null> {
    const width = ref<number | null>(null)
    let observer: ResizeObserver | null = null

    const stop = () => {
        observer?.disconnect()
        observer = null
    }

    watch(target, (el) => {
        stop()
        // The observer reports the first width as soon as it starts
        width.value = null
        if (!el || typeof ResizeObserver === 'undefined') return
        observer = new ResizeObserver(([entry]) => {
            width.value = Math.round(entry.contentRect.width)
        })
        observer.observe(el)
    }, { immediate: true, flush: 'post' })

    onBeforeUnmount(stop)
    return width
}
