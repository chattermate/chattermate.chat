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

// A card by the launcher with something to say and up to two buttons, for a chat UI
// layer's side on the page (its loader extension). The one-line peek (peekNudge.js) is
// the loader's own. Text only ever goes in through textContent.

const TEXT_MAX_CHARS = 280
const LABEL_MAX_CHARS = 60
const MAX_BUTTONS = 2
const LEAVE_MS = 200
// A bar along the bottom of the page, never something that covers it
const BAR_MAX_SHARE = 0.4
const BAR_GAP_PX = 12
export const CARD_BOTTOM_VAR = '--cm-card-bottom'

const line = function (value, max) {
  const text = String(value == null ? '' : value).replace(/\s+/g, ' ').trim()
  return text.length > max ? text.slice(0, max - 1).trimEnd() + '…' : text
}

/** How much of the bottom of the screen a bar of the page's own takes (a sticky "Add to
 * cart"), 0 for none. `ours`: whether an element is the widget's. */
export function bottomBarHeight(doc, ours) {
  const win = doc.defaultView
  if (!win || typeof doc.elementsFromPoint !== 'function') return 0
  const under = doc.elementsFromPoint(win.innerWidth / 2, win.innerHeight - 2)
  for (const hit of under) {
    if (ours(hit)) continue
    for (let el = hit; el && el !== doc.body && el !== doc.documentElement; el = el.parentElement) {
      const position = win.getComputedStyle(el).position
      if (position !== 'fixed' && position !== 'sticky') continue
      const height = win.innerHeight - el.getBoundingClientRect().top
      if (height > 0 && height < win.innerHeight * BAR_MAX_SHARE) return Math.round(height)
    }
  }
  return 0
}

/**
 * `card` = { text, note?, buttons: [{ id, label, primary? }], onButton(id), onClose() }.
 * A tapped button rests them all until the card is shown again or hidden; onClose is only
 * for the visitor's own closing (the ×, Escape).
 */
export function createActionCard(doc, { id, launcher, copy = function () { return ENGLISH_LOADER_COPY }, ours = function () { return false } }) {
  let el = null
  let current = null
  let leaveTimer = null

  const make = function (tag, className) {
    const node = doc.createElement(tag)
    node.className = className
    return node
  }

  function build() {
    el = make('div', 'cm-v2 wp-exclude-emoji')
    el.id = id
    el.setAttribute('role', 'group')
    el.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape') return
      event.stopPropagation()
      close()
    })
  }

  function close() {
    const closed = current
    // The keyboard goes back to the launcher the card spoke for
    const hadFocus = !!el && el.contains(doc.activeElement)
    hide()
    if (hadFocus) launcher.focus()
    if (closed && closed.onClose) closed.onClose()
  }

  function buttonFor(button, card) {
    const node = make('button', 'cm-card-button' + (button.primary ? ' cm-card-button--primary' : ''))
    node.type = 'button'
    node.dir = 'auto'
    node.textContent = line(button.label, LABEL_MAX_CHARS)
    node.addEventListener('click', function () {
      if (card !== current) return
      el.querySelectorAll('.cm-card-button').forEach(function (one) { one.disabled = true })
      card.onButton(button.id)
    })
    return node
  }

  function draw(card, text) {
    const said = make('p', 'cm-card-text')
    said.setAttribute('role', 'status')
    said.dir = 'auto'
    const parts = [said]
    if (card.note) {
      const note = make('p', 'cm-card-note')
      note.dir = 'auto'
      note.textContent = line(card.note, TEXT_MAX_CHARS)
      parts.push(note)
    }
    const buttons = (card.buttons || []).slice(0, MAX_BUTTONS)
    if (buttons.length) {
      const row = make('div', 'cm-card-buttons')
      buttons.forEach(function (button) { row.appendChild(buttonFor(button, card)) })
      parts.push(row)
    }
    const dismiss = make('button', 'cm-card-close')
    dismiss.type = 'button'
    dismiss.setAttribute('aria-label', copy().dismiss)
    dismiss.textContent = '×'
    dismiss.addEventListener('click', close)
    parts.push(dismiss)
    el.replaceChildren(...parts)
    // Once it is on the page, so a screen reader hears it
    return function () { said.textContent = text }
  }

  /** Show the card, or put it in place of the one there is. False when it says nothing. */
  function show(card) {
    const text = line(card.text, TEXT_MAX_CHARS)
    if (!text) return false
    if (!el) build()
    clearTimeout(leaveTimer)
    const hadFocus = el.contains(doc.activeElement)
    current = card
    const say = draw(card, text)
    const bar = bottomBarHeight(doc, function (node) { return el.contains(node) || launcher.contains(node) || ours(node) })
    el.style.setProperty(CARD_BOTTOM_VAR, bar ? bar + BAR_GAP_PX + 'px' : '0px')
    if (!el.parentNode) doc.body.appendChild(el)
    launcher.classList.add('cm-has-card')
    if (hadFocus) (el.querySelector('.cm-card-button') || el.querySelector('.cm-card-close')).focus()
    // Next frame, so the entrance transitions from the hidden state
    requestAnimationFrame(function () {
      if (current !== card || !el) return
      say()
      el.classList.add('show')
    })
    return true
  }

  function hide() {
    current = null
    launcher.classList.remove('cm-has-card')
    if (!el || !el.parentNode) return
    el.classList.remove('show')
    clearTimeout(leaveTimer)
    leaveTimer = setTimeout(function () {
      if (el && el.parentNode && !current) el.parentNode.removeChild(el)
    }, LEAVE_MS)
  }

  function destroy() {
    hide()
    clearTimeout(leaveTimer)
    if (el && el.parentNode) el.parentNode.removeChild(el)
    el = null
  }

  return { show: show, hide: hide, destroy: destroy, isShown: function () { return current !== null } }
}
