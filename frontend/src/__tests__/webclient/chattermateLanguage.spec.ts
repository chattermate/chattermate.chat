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
import { nextTick } from 'vue'
import { api, bringUp, cleanupPage, fromFrame, loadLoader, resetPage } from './loaderHarness'
import MessageItem from '@/webclient/panel/MessageItem.vue'
import PanelWidget from '@/webclient/panel/PanelWidget.vue'
import { fakeController, mountWithController } from './panelFakeController'
import { applyWidgetLanguage } from '@/webclient/widget-language'
import { ENGLISH_SERVER_TEXT } from '@/webclient/server-text'

/** The language reaching the loader's labels and the panel's own DOM. */

const button = () => document.getElementById('chattermate-button') as HTMLElement

describe('the loader in the widget\'s language', () => {
    beforeEach(() => {
        resetPage()
        vi.stubGlobal('fetch', vi.fn())
    })
    afterEach(() => {
        api()?.destroy()
        cleanupPage()
    })

    it('relabels the launcher from the words the widget sends, and keeps English without them', async () => {
        await loadLoader()
        bringUp()
        fromFrame({ type: 'CUSTOMIZATION_UPDATE', data: { chat_bubble_color: '#2F5BEA' } })
        expect(button().getAttribute('aria-label')).toBe('Open chat')
        fromFrame({ type: 'CUSTOMIZATION_UPDATE', data: { chat_bubble_color: '#2F5BEA', copy: { openChat: 'Ouvrir le chat', closeChat: 'Fermer' } } })
        expect(button().getAttribute('aria-label')).toBe('Ouvrir le chat')
        api().open()
        expect(button().getAttribute('aria-label')).toBe('Fermer')
    })
})

describe('the panel in the widget\'s language', () => {
    afterEach(() => applyWidgetLanguage(null))

    const arabic = {
        code: 'ar',
        locale: 'ar',
        dir: 'rtl',
        copy: {
            panel: { joined: 'انضم {name} إلى المحادثة' },
            server: { offline: 'نحن غير متصلين الآن.' },
        },
    }

    it('draws the takeover note and a server notice in the language', async () => {
        const at = { created_at: '', session_id: '' }
        applyWidgetLanguage(arabic)
        const note = mountWithController(MessageItem, fakeController(), {
            message: { ...at, message_type: 'system', message: 'Priya joined the conversation', joinedBy: 'Priya' }, index: 0,
        })
        expect(note.get('.cm-joined__text').text()).toBe('انضم Priya إلى المحادثة')
        expect(note.findAll('.cm-joined__line')).toHaveLength(2)
        const notice = mountWithController(MessageItem, fakeController(), {
            message: { ...at, message_type: 'bot', message: ENGLISH_SERVER_TEXT.offline }, index: 0,
        })
        expect(notice.text()).toContain('نحن غير متصلين الآن.')
        note.unmount()
        notice.unmount()
    })

    it('sets lang and dir on the panel, and back to English', async () => {
        const wrapper = mountWithController(PanelWidget, fakeController())
        const root = () => wrapper.get('.chat-container').element
        expect(root().getAttribute('dir')).toBe('ltr')
        applyWidgetLanguage(arabic)
        await nextTick()
        expect(root().getAttribute('dir')).toBe('rtl')
        expect(root().getAttribute('lang')).toBe('ar')
        applyWidgetLanguage(null)
        await nextTick()
        expect(root().getAttribute('lang')).toBe('en')
        wrapper.unmount()
    })
})
