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
import { shallowMount } from '@vue/test-utils'
import FittedChatPreview from '@/components/agent/FittedChatPreview.vue'
import AgentChatPreviewPanel from '@/components/agent/AgentChatPreviewPanel.vue'

const WIDE = { windowWidth: 520, windowHeight: 400 }

const render = (props: Record<string, unknown> = {}) => shallowMount(FittedChatPreview, {
    props: { customization: { chat_style: 'POSTCARD' } as never, agentName: 'Ada', agentId: 'a1', previewWindow: WIDE, ...props },
})
const box = (wrapper: ReturnType<typeof render>) => wrapper.get('.chat-preview-fit')
const styleOf = (el: Element) => (el as HTMLElement).style

describe('FittedChatPreview', () => {
    it('draws the window at its own width and shrinks it once to the room it has', () => {
        const wrapper = render({ room: 260 })
        expect(styleOf(box(wrapper).element)).toMatchObject({ width: '260px', height: '200px' })
        const inner = styleOf(box(wrapper).element.firstElementChild!)
        expect(inner.width).toBe('520px')
        expect(inner.transform).toBe('scale(0.5)')
        expect(wrapper.getComponent(AgentChatPreviewPanel).props()).toMatchObject(WIDE)
    })

    it('leaves a window that fits as it is', () => {
        const wrapper = render({ previewWindow: { windowWidth: 400, windowHeight: 500 }, room: 460 })
        expect(styleOf(box(wrapper).element).width).toBe('400px')
        expect(styleOf(box(wrapper).element.firstElementChild!).transform).toBe('')
    })

    it.each([
        ['without a window', { previewWindow: null }],
        ['for an Ask AI design', { customization: { chat_style: 'AURORA' } as never }],
    ])('gives the panel all the room %s', (_when, props) => {
        const wrapper = render(props)
        expect(wrapper.find('.chat-preview-fit').exists()).toBe(false)
        expect(wrapper.getComponent(AgentChatPreviewPanel).props('windowWidth')).toBeUndefined()
    })
})
