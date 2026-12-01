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
import { mount } from '@vue/test-utils'
import AskAiPanel from '@/webclient/AskAiPanel.vue'

/** The latest answer's follow-up choices show in the Ask AI palette too (#535). */

let wrapper: any

afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
})

const question = { message: 'Can I pay later?', message_type: 'user' }
const answer = (quick_replies: unknown) => ({ message: 'Yes, by link.', message_type: 'bot', attributes: { quick_replies } })

const panel = (messages: unknown[], extra: Record<string, unknown> = {}) => (wrapper = mount(AskAiPanel, {
    props: {
        messages,
        draft: '',
        agentName: 'Ada',
        suggestions: [],
        placeholder: 'Ask',
        inputEnabled: true,
        loading: false,
        showCitations: false,
        active: false,
        hotkey: false,
        displayText: (_index: number, text: string) => text,
        isStreaming: () => false,
        canStartNewChat: false,
        startingNewChat: false,
        newChatArmed: false,
        ...extra,
    } as any,
}))

const chips = () => wrapper.findAll('[aria-label="Follow-up questions"] button')

describe('Ask AI follow-up choices', () => {
    it('shows the latest answer\'s choices and asks the one tapped', async () => {
        panel([question, answer(['Send me a link', 'Talk to a person'])])
        expect(chips().map((c: any) => c.text())).toEqual(['Send me a link', 'Talk to a person'])
        await chips()[0].trigger('click')
        expect(wrapper.emitted('ask')).toEqual([['Send me a link']])
    })

    it('shows none while the answer is typing out or a reply is on its way', () => {
        panel([question, answer(['Send me a link'])], { isStreaming: () => true })
        expect(chips()).toHaveLength(0)
        wrapper.unmount()
        panel([question, answer(['Send me a link'])], { loading: true })
        expect(chips()).toHaveLength(0)
    })

    it('shows none under an older answer', () => {
        panel([question, answer(['Send me a link']), { message: 'Thanks', message_type: 'user' }])
        expect(chips()).toHaveLength(0)
    })

    it('disables them while a message cannot be sent', () => {
        panel([question, answer(['Send me a link'])], { inputEnabled: false })
        expect(chips()[0].attributes('disabled')).toBeDefined()
    })
})
