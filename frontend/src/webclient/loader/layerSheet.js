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

import { CONTENT_HEIGHT_VAR } from './panelMotion.js'
import { PHONE_MAX_WIDTH } from './pushLayout.js'

// The chat on a phone while a chat UI layer opens it (layerWindow.js, phone: 'sheet'):
// from the bottom of the screen, as tall as what it shows, over the dimmed page. The
// frame gives its height up (WIDGET_CONTENT_HEIGHT null) as soon as the visitor writes
// or there is a conversation, and the chat then grows to the full screen it always had.

export const PHONE_SHEET = 'sheet'
// What stays of the page above it, to tap or to see
const MAX_HEIGHT = 85
const RADIUS_PX = 20
const EASE_OUT = 'cubic-bezier(.16,1,.3,1)'
const EASE_IN = 'cubic-bezier(.4,0,1,1)'

/** `ids` = { container, backdrop }; `height`: until the frame says how tall it is. */
export function layerSheetCss(ids, height, zIndex) {
  const c = `#${ids.container}.cm-v2`
  const dim = `#${ids.backdrop}`
  const phone = `(max-width: ${PHONE_MAX_WIDTH}px)`
  const tall = (unit) => `min(var(${CONTENT_HEIGHT_VAR}, ${height}px), ${MAX_HEIGHT}${unit})`
  return `
      @media ${phone} {
        /* Held by the bottom edge, so it grows upwards */
        ${c} { top: auto !important; }
        ${c}.cm-starting, ${c}.cm-settling, ${c}.cm-fitted {
          height: ${tall('vh')} !important;
          height: ${tall('dvh')} !important;
          border-radius: ${RADIUS_PX}px ${RADIUS_PX}px 0 0 !important;
        }
        ${c} .chattermate-iframe { height: 100% !important; }
        ${dim} {
          display: block;
          background: rgba(9, 9, 14, .45);
          z-index: ${zIndex};
          opacity: 0;
          visibility: hidden;
        }
        ${dim}.active { opacity: 1; visibility: visible; }
      }
      @media ${phone} and (prefers-reduced-motion: no-preference) {
        ${c} { transform: translateY(100%); transition: transform 240ms ${EASE_IN}, visibility 0s linear 240ms; opacity: 1; }
        ${c}.active { transform: none; transition: transform 420ms ${EASE_OUT}, height 320ms ${EASE_OUT}, border-radius 320ms ${EASE_OUT}; }
        ${dim} { transition: opacity 220ms ease, visibility 0s linear 220ms; }
        ${dim}.active { transition: opacity 220ms ease; }
      }`
}
