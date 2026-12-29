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

import { onMounted, onUnmounted, type Ref } from 'vue'
import { isAtBottom } from './useStickyScroll'

// Within this of the end still counts as reading the newest message.
const NEAR_BOTTOM_PX = 40

/**
 * Keeps the chat log on its newest message when the log changes size, or a
 * picture in it loads and makes it longer. The chat can load its history while its
 * frame is still hidden or being sized (a help drawer opened from the page), and
 * the scroll made then lands at the top. Somebody who scrolled up to read stays
 * where they are.
 */
export function useStickToBottom(container: Ref<HTMLElement | null>, scrollToBottom: () => void) {
    let atBottom = true
    let observer: ResizeObserver | null = null
    // Kept from mount: the template ref is already cleared when onUnmounted runs
    let log: HTMLElement | null = null
    let lastTop = 0

    const follow = () => { if (atBottom) scrollToBottom() }

    const onScroll = () => {
        // A hidden log has no size to judge by
        if (!log || log.clientHeight === 0) return
        // Only moving up leaves the end: our own scroll is reported a frame late,
        // and a picture may have made the log longer in between
        if (isAtBottom(log, NEAR_BOTTOM_PX)) atBottom = true
        else if (log.scrollTop < lastTop) atBottom = false
        lastTop = log.scrollTop
    }

    onMounted(() => {
        log = container.value
        if (!log || typeof ResizeObserver === 'undefined') return
        log.addEventListener('scroll', onScroll, { passive: true })
        // A load doesn't bubble
        log.addEventListener('load', follow, { capture: true })
        observer = new ResizeObserver(follow)
        observer.observe(log)
    })

    onUnmounted(() => {
        observer?.disconnect()
        log?.removeEventListener('scroll', onScroll)
        log?.removeEventListener('load', follow, { capture: true })
        log = null
    })
}
