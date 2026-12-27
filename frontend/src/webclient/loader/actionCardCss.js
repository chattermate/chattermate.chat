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
import { ENGLISH_LOADER_COPY } from './loaderCopy.js'
import { CARD_BOTTOM_VAR } from './actionCard.js'
import { EASE_OUT, panelShadow } from './panelMotion.js'
import { PHONE_MAX_WIDTH } from './pushLayout.js'

const FONT = '-apple-system, BlinkMacSystemFont, system-ui, sans-serif'
const PHONE_GAP_PX = 12
// In the middle of a wider phone or a small tablet
const BAR_MAX_WIDTH_PX = 480

/**
 * The card by the launcher (actionCard.js): the panel's surface and long shadow, above
 * the launcher; on a phone across the screen in the launcher's place, and over the
 * page's own bar at the bottom when it has one. `ids` = { button, card }.
 */
export function actionCardCss(ids, layout, frame) {
  const c = `#${ids.card}.cm-v2`
  const dark = frame.elevation === 'dark'
  const surface = dark ? '#17151F' : '#FFFFFF'
  const text = dark ? '#ECEAFA' : '#2A2A33'
  const line = dark ? 'rgba(236,234,250,.28)' : 'rgba(42,42,51,.28)'
  return `
      ${c} {
        position: fixed;
        bottom: max(${layout.peekBottom}px, var(${CARD_BOTTOM_VAR}, 0px));
        ${layout.side}: ${layout.sideOffset}px;
        z-index: ${layout.zIndex};
        width: 320px;
        max-width: calc(100vw - 32px);
        box-sizing: border-box;
        padding: 16px;
        border-radius: ${Math.min(frame.radius, 20)}px;
        box-shadow: ${panelShadow(frame)};
        background: ${surface};
        color: ${text};
        font: 400 14.5px/21px ${FONT};
        text-align: start;
        opacity: 0;
        transform: translateY(10px) scale(.96);
        transform-origin: bottom ${layout.side};
        transition: opacity 120ms ease, transform 200ms ${EASE_OUT};
        pointer-events: none;
      }
      ${c}.show {
        opacity: 1;
        transform: none;
        transition: opacity 200ms ease, transform 320ms ${EASE_OUT};
        pointer-events: auto;
      }
      ${c} p { margin: 0; padding: 0; color: inherit; font: inherit; }
      ${c} .cm-card-text { padding-inline-end: 28px; overflow-wrap: anywhere; }
      ${c} .cm-card-note { margin-top: 4px; font-size: 13px; line-height: 18px; opacity: .72; }
      ${c} .cm-card-buttons { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
      ${c} .cm-card-button {
        min-height: 36px;
        max-width: 100%;
        margin: 0;
        padding: 7px 14px;
        border: 1px solid ${line};
        border-radius: 10px;
        background: none;
        color: inherit;
        font: 500 14px/20px ${FONT};
        letter-spacing: normal;
        text-align: start;
        text-transform: none;
        cursor: pointer;
      }
      ${c} .cm-card-button--primary { border-color: ${text}; background: ${text}; color: ${surface}; }
      ${c} .cm-card-button:disabled { opacity: .55; cursor: default; }
      ${c} .cm-card-close {
        position: absolute;
        top: 8px;
        inset-inline-end: 8px;
        width: 32px;
        height: 32px;
        margin: 0;
        padding: 0;
        border: 0;
        border-radius: 9px;
        background: none;
        color: inherit;
        opacity: .7;
        font: 400 18px/1 ${FONT};
        cursor: pointer;
      }
      ${c} button:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
      ${c} .cm-card-button--primary:focus-visible { outline-color: ${text}; }
      @media (max-width: ${PHONE_MAX_WIDTH}px) {
        ${c} {
          bottom: max(${PHONE_GAP_PX}px, env(safe-area-inset-bottom, 0px), var(${CARD_BOTTOM_VAR}, 0px));
          left: ${PHONE_GAP_PX}px;
          right: ${PHONE_GAP_PX}px;
          width: auto;
          max-width: ${BAR_MAX_WIDTH_PX}px;
          margin-inline: auto;
        }
        ${c} .cm-card-button { min-height: 44px; }
        ${c} .cm-card-close { width: 44px; height: 44px; top: 4px; inset-inline-end: 4px; }
        ${c} .cm-card-text { padding-inline-end: 36px; }
        #${ids.button}.cm-has-card { visibility: hidden; }
      }
      @media (prefers-reduced-motion: reduce) {
        ${c}, ${c}.show { transform: none; transition: opacity 150ms linear; }
      }
`
}
