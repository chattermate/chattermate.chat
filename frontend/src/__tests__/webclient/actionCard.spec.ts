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
import { bottomBarHeight, createActionCard } from '@/webclient/loader/actionCard.js'
import { actionCardCss } from '@/webclient/loader/actionCardCss.js'

/** The card a chat UI layer puts by the launcher. */

const ID = 'chattermate-card'
const el = () => document.getElementById(ID)
const buttons = () => [...el()!.querySelectorAll<HTMLButtonElement>('.cm-card-button')]
const close = () => el()!.querySelector<HTMLButtonElement>('.cm-card-close')!

let launcher: HTMLElement
let cards: ReturnType<typeof createActionCard>
const asked = (fields: Record<string, unknown> = {}) => ({
    text: 'Not sure about size?', note: '', buttons: [{ id: 'one', label: 'How do I wash it?', primary: true }, { id: 'two', label: 'Ask a question' }],
    onButton: vi.fn(), onClose: vi.fn(), ...fields,
})

beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('requestAnimationFrame', (run: () => void) => { run(); return 0 })
    launcher = document.createElement('button')
    document.body.replaceChildren(launcher)
    cards = createActionCard(document, { id: ID, launcher })
})
afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
})

describe('the card', () => {
    it('says it as text, whatever is in it, with at most two buttons', () => {
        const card = asked({ text: '  <img src=x>\n is new ', note: 'One use per customer.',
            buttons: [1, 2, 3].map(id => ({ id: String(id), label: `Button ${id}` })) })
        expect(cards.show(card)).toBe(true)
        expect(el()!.querySelector('.cm-card-text')!.textContent).toBe('<img src=x> is new')
        expect(el()!.querySelector('img')).toBeNull()
        expect(el()!.querySelector('.cm-card-note')!.textContent).toBe('One use per customer.')
        expect(buttons().map(button => button.textContent)).toEqual(['Button 1', 'Button 2'])
        expect(el()!.classList.contains('show') && launcher.classList.contains('cm-has-card')).toBe(true)
    })

    it('says nothing when there is nothing to say', () => {
        expect([cards.show(asked({ text: ' ' })), cards.show(asked({ text: undefined }))]).toEqual([false, false])
        expect(el()).toBeNull()
    })

    it('cuts a text too long for it', () => {
        cards.show(asked({ text: 'word '.repeat(100) }))
        const text = el()!.querySelector('.cm-card-text')!.textContent!
        expect(text.length).toBeLessThanOrEqual(280)
        expect(text.endsWith('…')).toBe(true)
    })

    it('takes one tap, and rests until it is shown again', () => {
        const card = asked()
        cards.show(card)
        buttons()[0].click()
        buttons()[1].click()
        expect(card.onButton.mock.calls).toEqual([['one']])
        cards.show(asked({ text: 'LINEN10 is added to your cart.' }))
        expect(buttons().some(button => button.disabled)).toBe(false)
        expect(document.querySelectorAll(`#${ID}`)).toHaveLength(1)
    })

    it('closes with its × or Escape, tells who showed it, and hands the keyboard back', () => {
        for (const leave of [() => close().click(), () => close().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))]) {
            const card = asked()
            cards.show(card)
            close().focus()
            leave()
            expect(card.onClose).toHaveBeenCalledOnce()
            expect(document.activeElement).toBe(launcher)
            expect(cards.isShown()).toBe(false)
            vi.runAllTimers()
            expect(el()).toBeNull()
        }
    })

    it('goes quietly when it is hidden, unless it is shown again meanwhile', () => {
        const card = asked()
        cards.show(card)
        cards.hide()
        cards.show(asked({ text: 'Again' }))
        vi.runAllTimers()
        expect(el()!.textContent).toContain('Again')
        cards.destroy()
        expect(el()).toBeNull()
        expect(card.onClose).not.toHaveBeenCalled()
    })
})

describe('a bar of the page at the bottom', () => {
    const under = (style: string, top: number) => {
        const bar = document.createElement('div')
        bar.setAttribute('style', style)
        const inside = document.createElement('span')
        bar.append(inside)
        document.body.append(bar)
        bar.getBoundingClientRect = () => ({ top }) as DOMRect
        document.elementsFromPoint = () => [launcher, inside, document.body]
        return bottomBarHeight(document, (node: Element) => node === launcher)
    }

    it.each([
        ['a fixed bar', 'position: fixed', window.innerHeight - 64, 64],
        ['a sticky one', 'position: sticky', window.innerHeight - 50, 50],
        ['the page itself', '', 0, 0],
        ['something over the whole page', 'position: fixed', 0, 0],
    ])('%s', (_name, style, top, height) => expect(under(style, top)).toBe(height))

    it('lifts the card over it', () => {
        under('position: fixed', window.innerHeight - 64)
        cards.show(asked())
        expect(el()!.style.getPropertyValue('--cm-card-bottom')).toBe('76px')
    })
})

it('is styled for the panel\'s look', () => {
    const layout = { side: 'left', sideOffset: 24, peekBottom: 90, zIndex: 7 }
    const css = (elevation: string) => actionCardCss({ button: 'b', card: 'c' }, layout, { elevation, radius: 30 })
    expect(css('dark')).toContain('background: #17151F')
    expect(css('light')).toContain('background: #FFFFFF')
    expect(css('light')).toContain('left: 24px')
    expect(css('light')).toContain('#b.cm-has-card { visibility: hidden; }')
})
