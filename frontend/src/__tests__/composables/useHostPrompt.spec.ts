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

import { describe, it, expect, vi, afterEach } from 'vitest'
import { createApp, nextTick, ref, type App } from 'vue'
import { useHostPrompt } from '@/composables/useHostPrompt'
import type { Message } from '@/types/chat'
import type { HostPrompt, PageChip, PendingConfirm } from '@/webclient/actions/hostActionsClient'

const chatMessage = (message: string, message_type = 'bot'): Message => ({
    message, message_type, created_at: '2026-01-01T00:00:00Z', session_id: 's1',
})

const prompt = (message: string, source: HostPrompt['source'], chips: PageChip[] = []): HostPrompt =>
    ({ message, chips, open: true, source })

let app: App | null = null

// useHostActions registers an unmount hook, so the composable runs inside a component.
const setup = (initial: Message[] = []) => {
    const messages = ref<Message[]>(initial)
    const loading = ref(false)
    const revealing = ref(false)
    const sendQuickAction = vi.fn()
    const afterAnswer = vi.fn()
    const listeners = new Map<string, (data: unknown) => void>()
    const on = (event: string, listener: (data: unknown) => void) => { listeners.set(event, listener) }
    let result!: ReturnType<typeof useHostPrompt>
    app = createApp({
        setup() {
            result = useHostPrompt({ messages, loading, revealing, on, emit: vi.fn(), sendQuickAction, afterAnswer })
            return () => null
        },
    })
    app.mount(document.createElement('div'))
    const serverSends = (event: string, data: unknown) => listeners.get(event)?.(data)
    return { ...result, messages, loading, revealing, sendQuickAction, afterAnswer, serverSends }
}

const actionChip: PageChip = { label: 'Apply coupon', kind: 'action', value: 'apply_coupon' }

describe('useHostPrompt', () => {
    afterEach(() => {
        app?.unmount()
        app = null
    })

    it('hides a journey message that is already in the chat', () => {
        const host = setup([chatMessage('Pick a plan')])
        host.hostPrompt.value = prompt('Pick a plan', 'journey')
        expect(host.shownPrompt.value).toBeNull()
    })

    it('still shows a page message whose text is already in the chat', () => {
        const host = setup([chatMessage('Pick a plan')])
        host.hostPrompt.value = prompt('Pick a plan', 'host')
        expect(host.shownPrompt.value?.message).toBe('Pick a plan')
    })

    it("shows a message a chat UI layer has for the page, and keeps it with the answer", () => {
        const host = setup()
        host.showHostPrompt({ message: 'Does it run large? No.', chips: [], open: false, source: 'host' })
        expect(host.shownPrompt.value?.message).toBe('Does it run large? No.')
        host.takeAnsweredPrompt()
        expect(host.messages.value.map(m => m.message)).toEqual(['Does it run large? No.'])
        expect(host.shownPrompt.value).toBeNull()
    })

    it('hides the message while a reply is still typing out', () => {
        const host = setup()
        host.hostPrompt.value = prompt('Need help?', 'host')
        host.revealing.value = true
        expect(host.shownPrompt.value).toBeNull()
    })

    describe('a step\'s reply buttons', () => {
        const chips: PageChip[] = [{ label: 'Small', kind: 'text', value: 'Small' }, { label: 'Large', kind: 'text', value: 'Large' }]
        const withStep = () => {
            const host = setup()
            host.hostPrompt.value = prompt('Which size?', 'journey', chips)
            return host
        }

        it('wait for a reply to type out', () => {
            const host = withStep()
            host.revealing.value = true
            expect(host.replyChips.value).toEqual([])
            host.revealing.value = false
            expect(host.replyChips.value.map(c => c.label)).toEqual(['Small', 'Large'])
        })

        it('step aside while the latest answer offers its own choices, until anyone writes again', () => {
            const host = setup([{ ...chatMessage('Which colour?'), attributes: { quick_replies: ['Blue', 'Green'] } }])
            host.hostPrompt.value = prompt('Which size?', 'journey', chips)
            expect(host.replyChips.value).toEqual([])
            host.messages.value.push(chatMessage('Blue', 'user'))
            expect(host.replyChips.value.map(c => c.label)).toEqual(['Small', 'Large'])
        })

        it('hide the moment one is tapped, until what it started has typed out', async () => {
            const host = withStep()
            host.onPageChip(chips[0])
            expect(host.sendQuickAction).toHaveBeenCalledWith('Small')
            expect(host.replyChips.value).toEqual([])
            host.revealing.value = true
            await nextTick()
            host.revealing.value = false
            await nextTick()
            expect(host.replyChips.value.map(c => c.label)).toEqual(['Small', 'Large'])
        })

        it('come back if nothing comes of a tap', async () => {
            vi.useFakeTimers()
            try {
                const host = withStep()
                host.onPageChip(chips[0])
                await nextTick()
                expect(host.replyChips.value).toEqual([])
                await vi.advanceTimersByTimeAsync(10_000)
                expect(host.replyChips.value.map(c => c.label)).toEqual(['Small', 'Large'])
            } finally {
                vi.useRealTimers()
            }
        })
    })

    it('hides the message while a reply is being written', () => {
        const host = setup()
        host.hostPrompt.value = prompt('Need help?', 'host')
        host.loading.value = true
        expect(host.shownPrompt.value).toBeNull()
    })

    describe('takeAnsweredPrompt', () => {
        it('stores an answered page message and clears it', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Need help?', 'host')
            expect(host.takeAnsweredPrompt()).toEqual({ host_prompt: 'Need help?', host_prompt_source: 'host' })
            expect(host.hostPrompt.value).toBeNull()
            expect(host.messages.value.map(m => m.message)).toEqual(['Need help?'])
        })

        it('keeps a journey step until the step moves on', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Pick a plan', 'journey')
            expect(host.takeAnsweredPrompt()).toEqual({ host_prompt: 'Pick a plan', host_prompt_source: 'journey' })
            expect(host.hostPrompt.value?.message).toBe('Pick a plan')
            // Now in the chat, so it isn't shown (or stored) a second time.
            expect(host.shownPrompt.value).toBeNull()
            expect(host.takeAnsweredPrompt()).toEqual({})
        })

        it('adds nothing when no message is shown', () => {
            const host = setup([chatMessage('Hi')])
            expect(host.takeAnsweredPrompt()).toEqual({})
            expect(host.messages.value).toHaveLength(1)
        })

        it('puts the message where it appeared, before anything that arrived since', async () => {
            const host = setup([chatMessage('Hello')])
            host.hostPrompt.value = prompt('Need help?', 'host')
            await nextTick()
            host.messages.value.push(chatMessage('A reply'))
            await nextTick()
            host.takeAnsweredPrompt()
            expect(host.messages.value.map(m => m.message)).toEqual(['Hello', 'Need help?', 'A reply'])
        })
    })

    describe('an action reply', () => {
        it('joins the chat with the step message when nothing else is under way', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Want a discount?', 'journey', [actionChip])
            host.onPageChip(actionChip)
            expect(host.messages.value.map(m => [m.message, m.message_type])).toEqual([
                ['Want a discount?', 'bot'],
                ['Apply coupon', 'user'],
            ])
        })

        it('brings the chat to its end, as sending a message does', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Want a discount?', 'journey', [actionChip])
            host.onPageChip(actionChip)
            expect(host.afterAnswer).toHaveBeenCalledOnce()
        })

        it('stays out of the chat while another action is running', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Want a discount?', 'journey', [actionChip])
            host.chipBusy.value = true
            host.onPageChip(actionChip)
            expect(host.messages.value).toEqual([])
            expect(host.afterAnswer).not.toHaveBeenCalled()
        })

        it('stays out of the chat (and the replies are withdrawn) while an action awaits confirmation', () => {
            const host = setup()
            host.hostPrompt.value = prompt('Want a discount?', 'journey', [actionChip])
            host.pendingConfirm.value = { request: {} } as PendingConfirm
            host.onPageChip(actionChip)
            expect(host.messages.value).toEqual([])
            expect(host.replyChips.value).toEqual([])
        })
    })

    it('a message sent while a confirm card waits names the card, which goes', () => {
        const host = setup()
        expect(host.takePassedCard()).toEqual({})
        host.serverSends('action_request', {
            call_id: 'call-9', name: 'set_behaviour', label: 'Change how the agent behaves', args: {},
            confirm: 'always', timeout_s: 20,
        })
        expect(host.pendingConfirm.value?.request.call_id).toBe('call-9')

        expect(host.takePassedCard()).toEqual({ passed_card: 'call-9' })
        expect(host.pendingConfirm.value).toBeNull()
        // Named again: the server may have refused the first message before closing the call
        expect(host.takePassedCard()).toEqual({ passed_card: 'call-9' })
    })

    it('sends a text reply through the message box', () => {
        const host = setup()
        const chip: PageChip = { label: 'Yes please', kind: 'text', value: 'Yes please' }
        host.hostPrompt.value = prompt('Want a tour?', 'journey', [chip])
        host.onPageChip(chip)
        expect(host.sendQuickAction).toHaveBeenCalledWith('Yes please')
        expect(host.messages.value).toEqual([])
    })
})
