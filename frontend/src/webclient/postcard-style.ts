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
 * The Postcard chat style: a wide, short window that leaves the page in view. What it
 * opens with sits side by side, the questions are chips, and it grows with the
 * conversation. Its colours are the agent's own, as in the Classic style.
 */
export const POSTCARD_STYLE = 'POSTCARD'

export const isPostcardStyle = (chatStyle?: string | null): boolean => chatStyle === POSTCARD_STYLE

/**
 * The loader's corner window for it (loader/layerWindow.js), px: `height` until the
 * panel says how tall its content is, then between `minHeight` and `maxHeight`. On a
 * phone it opens as a sheet (loader/layerSheet.js).
 */
export const POSTCARD_WINDOW = { width: 520, height: 400, minHeight: 300, maxHeight: 580, phone: 'sheet' } as const
