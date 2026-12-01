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
import { h } from 'vue'
import { mount } from '@vue/test-utils'
import AskAiPanel from '@/webclient/AskAiPanel.vue'

/** What the page adds is drawn in the Ask AI palette itself (#535). */

let wrapper: any

afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
})

const question = { message: 'Where is billing?', message_type: 'user' }
const answer = { message: 'Under Settings.', message_type: 'bot' }

const panel = (messages: unknown[], extra: Record<string, unknown> = {}, slots: Record<string, unknown> = {}) =>
    (wrapper = mount(AskAiPanel, {
        props: {
            messages,
            draft: '',
            agentName: 'Ada',
            suggestions: ['How do I start?'],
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
        slots: slots as any,
    }))

const texts = () => wrapper.findAll('.askai__turn').map((t: any) => t.text())

describe('Ask AI palette: what the page adds', () => {
    it('shows a page message with no conversation yet, instead of the welcome', () => {
        panel([], { pageMessage: 'Want help setting up billing?' })
        expect(texts()).toEqual(['Want help setting up billing?'])
        expect(wrapper.text()).not.toContain('How do I start?')
    })

    it('keeps the page message in its place once the conversation moves on', () => {
        panel([question, answer], {
            pageMessage: 'Start by opening billing.',
            pageMessageBefore: (message: { message: string }) => message.message === answer.message,
        })
        expect(texts()).toEqual(['Where is billing?', 'Start by opening billing.', 'Under Settings.'])
    })

    it('puts the page message last when nothing came after it', () => {
        panel([question, answer], { pageMessage: 'Start by opening billing.', pageMessageBefore: () => false })
        expect(texts().at(-1)).toBe('Start by opening billing.')
    })

    it('offers the page\'s replies and says which one was picked', async () => {
        panel([], { pageMessage: 'Shall I open it?', pageReplies: ['Open it for me', 'Not now'] })
        const replies = wrapper.findAll('[aria-label="Suggested replies"] button')
        expect(replies.map((r: any) => r.text())).toEqual(['Open it for me', 'Not now'])
        await replies[1].trigger('click')
        expect(wrapper.emitted('pageReply')).toEqual([[1]])
    })

    it('holds the replies back while they cannot be used', () => {
        panel([], { pageMessage: 'Shall I open it?', pageReplies: ['Open it for me'], pageRepliesDisabled: true })
        expect(wrapper.find('[aria-label="Suggested replies"] button').attributes('disabled')).toBeDefined()
    })

    it('shows a tapped page reply as the visitor\'s choice, not as a question', () => {
        panel([
            { message: 'Now let me open your invoices.', message_type: 'bot', attributes: { source: 'journey' } },
            { message: 'Open it for me', message_type: 'user', attributes: { source: 'journey' } },
            question,
        ])
        expect(wrapper.find('.askai__picked').text()).toBe('You chose: Open it for me')
        expect(wrapper.findAll('.askai__question').map((q: any) => q.text())).toEqual(['Where is billing?'])
    })

    it('draws the guide on top, receipts after their message and a card below, with or without a conversation', () => {
        panel([], {}, { top: () => h('div', { class: 'guide' }, 'Guide') })
        expect(wrapper.find('.guide').exists()).toBe(true)
        expect(wrapper.text()).toContain('How do I start?')
        wrapper.unmount()

        panel([question, answer], {}, {
            top: () => h('div', { class: 'guide' }, 'Guide'),
            afterTurn: ({ index }: { index: number }) => (index === 0 ? h('p', { class: 'receipt' }, 'Opened billing') : null),
            tail: () => h('div', { class: 'confirm' }, 'Send an invoice?'),
        })
        const html = wrapper.html()
        expect(html.indexOf('Guide')).toBeLessThan(html.indexOf('Where is billing?'))
        expect(html.indexOf('Opened billing')).toBeGreaterThan(html.indexOf('Where is billing?'))
        expect(html.indexOf('Opened billing')).toBeLessThan(html.indexOf('Under Settings.'))
        expect(html.indexOf('Send an invoice?')).toBeGreaterThan(html.indexOf('Under Settings.'))
        expect(wrapper.findAll('.receipt')).toHaveLength(1)
    })
})
