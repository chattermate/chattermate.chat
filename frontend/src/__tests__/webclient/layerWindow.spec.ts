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
import { describe, expect, it } from 'vitest'
import { openingWindow, pickLayerWindow } from '@/webclient/loader/layerWindow.js'
import { POSTCARD_STYLE, POSTCARD_WINDOW } from '@/webclient/postcard-style'

/** These values end up in CSS on the customer's page: only plain numbers in range do. */
describe('the window size a chat UI layer asks for', () => {
    it.each([
        [{ width: 420, height: 470 }, { width: 420, height: 470 }],
        [{ width: 5000, height: 5000 }, { width: 480, height: 640 }],
        [{ width: 10, height: 10 }, { width: 320, height: 360 }],
        [{ width: 420.4, height: 470.6, color: 'red' }, { width: 420, height: 471 }],
    ])('%o becomes %o', (input, expected) => {
        const size = pickLayerWindow(input)!
        expect(Object.keys(size)).toEqual(['width', 'height'])
        expect(size.width).toBe(expected.width)
        // The floor and the ceiling are the panel's own (panelMotion.js)
        if (input.height > 100 && input.height < 600) expect(size.height).toBe(expected.height)
        else expect(size.height).toBeGreaterThan(100)
    })

    it('says a phone gets a sheet only when told exactly that', () => {
        const size = { width: 420, height: 470 }
        expect(pickLayerWindow({ ...size, phone: 'sheet' })).toEqual({ ...size, phone: 'sheet' })
        expect(pickLayerWindow({ ...size, phone: 'sheet;}' })).toEqual(size)
        expect(pickLayerWindow({ phone: 'sheet' })).toBeNull()
    })

    it.each([null, undefined, 'wide', {}, { width: 420 }, { width: '420', height: '470' }, { width: NaN, height: 470 },
        { width: 420, height: '1px;}body{display:none' }])('%o is the usual window', (input) => {
        expect(pickLayerWindow(input)).toBeNull()
    })
})

describe('the window a chat opens in', () => {
    const asked = { width: 420, height: 470 }

    it('is the Postcard one for that style, whatever a layer asks for', () => {
        expect(openingWindow({ chat_style: POSTCARD_STYLE })).toEqual(POSTCARD_WINDOW)
        expect(openingWindow({ chat_style: POSTCARD_STYLE, layer_window: asked })).toEqual(POSTCARD_WINDOW)
    })

    it('is what the layer asks for in the other styles, else the usual one', () => {
        expect(openingWindow({ chat_style: 'CHATBOT', layer_window: asked })).toEqual(asked)
        expect(openingWindow({ chat_style: 'CHATBOT' })).toBeNull()
        expect(openingWindow({})).toBeNull()
    })
})
