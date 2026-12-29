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

import { afterEach, describe, expect, it } from 'vitest'
import { nextTick, ref } from 'vue'
import type { VueWrapper } from '@vue/test-utils'
import PanelWidget from '@/webclient/panel/PanelWidget.vue'
import { PANEL_COPY } from '@/webclient/copy'
import { POSTCARD_STYLE } from '@/webclient/postcard-style'
import type { ChatStyle } from '@/types/agent'
import { fakeController, mountWithController, type FakeController } from './panelFakeController'

/** The Postcard chat style: a short, wide panel, so the opening keeps only what matters there. */

const HELP_URL = 'https://help.example.com'

let wrapper: VueWrapper<any> | undefined
let ctrl: FakeController

afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
})

const open = (chat_style: ChatStyle = POSTCARD_STYLE) => {
    ctrl = fakeController({
        customization: ref({ chat_style, welcome_subtitle: 'How can we help today?' }),
        quickActions: ref(['Track my order', 'Talk to a person']),
        helpCenterUrl: ref<string | null>(HELP_URL),
    })
    ctrl.hostCapabilities.value = { ...ctrl.hostCapabilities.value, expand: true }
    wrapper = mountWithController(PanelWidget, ctrl)
}
const helpLinks = (where: string) => wrapper!.findAll(`${where} a[href="${HELP_URL}"]`)
const expand = () => wrapper!.find(`.cm-header [aria-label="${PANEL_COPY.expand}"]`)

describe('the Postcard style', () => {
    it('opens with the headline and the suggestions, without the large mark', async () => {
        open()
        expect(wrapper!.get('.cm-panel').classes()).toContain('cm-postcard')
        expect(wrapper!.get('.cm-start__headline').text()).toBe('How can we help today?')
        expect(wrapper!.find('.cm-start .cm-mark').exists()).toBe(false)
        const suggestions = wrapper!.findAll('.cm-suggestion')
        expect(suggestions.map(one => one.text())).toEqual(['Track my order', 'Talk to a person'])
    })

    it('has the help center in the header instead of a row', () => {
        open()
        expect(helpLinks('.cm-start')).toHaveLength(0)
        const [link] = helpLinks('.cm-header')
        expect(link.attributes()).toMatchObject({ target: '_blank', rel: 'noopener noreferrer' })
        expect(link.attributes('aria-label')).toContain(PANEL_COPY.helpCenter)
    })

    it('has no help link without a help center', async () => {
        open()
        ctrl.helpCenterUrl.value = null
        await nextTick()
        expect(helpLinks('.cm-panel')).toHaveLength(0)
    })

    it('offers the bigger window once there is a conversation', async () => {
        open()
        expect(expand().exists()).toBe(false)
        ctrl.messages.value = [{ message: 'Hi', message_type: 'user', created_at: '', session_id: '' }]
        await nextTick()
        expect(expand().exists()).toBe(true)
    })

    it('leaves the other styles as they are', () => {
        open('CHATBOT')
        expect(wrapper!.get('.cm-panel').classes()).not.toContain('cm-postcard')
        expect(wrapper!.find('.cm-start .cm-mark').exists()).toBe(true)
        expect(helpLinks('.cm-start')).toHaveLength(1)
        expect(helpLinks('.cm-header')).toHaveLength(0)
        expect(expand().exists()).toBe(true)
    })
})
