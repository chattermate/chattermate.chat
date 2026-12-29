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
 * The dashboard's chat preview is drawn at the real window size chosen in
 * Placement, scaled down only when it wouldn't fit: past these bounds, or wider
 * than the space beside (or below) the settings.
 */
export const CHAT_PREVIEW_MAX = { width: 480, height: 600 } as const

export interface PreviewWindow {
    windowWidth: number
    windowHeight: number
}

/** How much to shrink the window: 1 when it fits as it is. */
export function chatPreviewScale({ windowWidth, windowHeight }: PreviewWindow, availableWidth?: number | null): number {
    const room = availableWidth && availableWidth > 0 ? availableWidth : Infinity
    return Math.min(1, CHAT_PREVIEW_MAX.width / windowWidth, CHAT_PREVIEW_MAX.height / windowHeight, room / windowWidth)
}
