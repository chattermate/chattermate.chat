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

import { PANEL_DEFAULT_HEIGHT, PANEL_MIN_CONTENT_HEIGHT } from './panelMotion.js'
import { PHONE_SHEET } from './layerSheet.js'
import { POSTCARD_WINDOW, isPostcardStyle } from '../postcard-style'

// The corner window a chat UI layer opens (reply_ui.window_size): its width, and how
// tall it is until the panel says how tall its content is. A size the site or the
// dashboard set always wins (panelMotion.js). On a phone it may open as a sheet
// (layerSheet.js) in place of the full screen.

const MIN_WIDTH = 320
const MAX_WIDTH = 480

const within = function (value, min, max) {
  return typeof value === 'number' && isFinite(value) ? Math.min(max, Math.max(min, Math.round(value))) : null
}

/** {width, height, phone?} the loader may use, from whatever the frame sent; null for the usual window. */
export function pickLayerWindow(input) {
  if (!input || typeof input !== 'object') return null
  const width = within(input.width, MIN_WIDTH, MAX_WIDTH)
  const height = within(input.height, PANEL_MIN_CONTENT_HEIGHT, PANEL_DEFAULT_HEIGHT)
  if (!width || !height) return null
  return input.phone === PHONE_SHEET ? { width, height, phone: PHONE_SHEET } : { width, height }
}

/** The corner window's size for a look: the Postcard style's own, else what a chat UI layer asks for, else null. */
export function openingWindow(look) {
  return isPostcardStyle(look.chat_style) ? POSTCARD_WINDOW : pickLayerWindow(look.layer_window)
}
