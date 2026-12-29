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
import { isRef, nextTick, ref, type Ref } from 'vue'
import { useComposer } from '@/composables/useComposer'
import type { StagedFile } from '@/composables/useStagedFiles'

const staged = (over: Partial<StagedFile> = {}): StagedFile => ({
    content: 'eA==', filename: 'a.png', type: 'image/png', size: 1, url: '', file_url: '', ...over,
})

interface SetupOptions {
    hasStartedChat?: boolean
    email?: string
    collectEmail?: boolean
    workflowAgent?: boolean
    attachments?: StagedFile[]
    cardWaiting?: boolean | Ref<boolean>
}

const setup = ({
    hasStartedChat = true,
    email = '',
    collectEmail = false,
    workflowAgent = false,
    attachments = [],
    cardWaiting = false,
}: SetupOptions = {}) => {
    const socket = {
        loading: ref(false),
        hasStartedChat: ref(hasStartedChat),
        connectionStatus: ref('connected'),
        sendMessage: vi.fn().mockResolvedValue(undefined),
    }
    const beforeSend = vi.fn().mockReturnValue({})
    const afterSend = vi.fn()
    const authorize = vi.fn().mockResolvedValue(true)
    const emailInput = ref(email)
    const uploadedAttachments = ref<StagedFile[]>(attachments)
    const isUploading = ref(false)
    const clearFiles = vi.fn(() => { uploadedAttachments.value = [] })
    const composer = useComposer({
        socket,
        emailGate: { emailInput, shouldCollectEmail: ref(collectEmail) },
        hasConversationToken: ref(true),
        isAskAnythingStyle: ref(false),
        uploadedAttachments,
        isUploading,
        clearFiles,
        authorize,
        beforeSend,
        afterSend,
        isWorkflowAgent: () => workflowAgent,
        cardWaiting: isRef(cardWaiting) ? cardWaiting : ref(cardWaiting),
    })
    return { ...composer, socket, beforeSend, afterSend, authorize, emailInput, uploadedAttachments, isUploading, clearFiles }
}

const keyEvent = (shiftKey: boolean) => ({
    key: 'Enter',
    shiftKey,
    preventDefault: vi.fn(),
    stopPropagation: vi.fn(),
}) as unknown as KeyboardEvent

describe('useComposer', () => {
    const originalRevoke = URL.revokeObjectURL
    afterEach(() => {
        URL.revokeObjectURL = originalRevoke
        vi.restoreAllMocks()
    })

    it('sends the typed message and clears the box', async () => {
        const composer = setup()
        composer.newMessage.value = 'hello'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('hello', '', [], {})
        expect(composer.newMessage.value).toBe('')
        expect(composer.beforeSend).toHaveBeenCalledOnce()
        expect(composer.afterSend).toHaveBeenCalledOnce()
    })

    it('holds a message typed during a reply and sends it when the reply lands', async () => {
        const composer = setup()
        composer.socket.loading.value = true
        composer.newMessage.value = 'one more thing'
        await composer.sendMessage()
        expect(composer.pendingSend.value).toBe(true)
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()

        composer.socket.loading.value = false
        await nextTick()
        await nextTick()
        expect(composer.pendingSend.value).toBe(false)
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('one more thing', '', [], {})
    })

    it('sends at once while the reply waits on a confirm card: the message answers it', async () => {
        const composer = setup({ cardWaiting: true })
        composer.beforeSend.mockReturnValue({ passed_card: 'call-1' })
        composer.socket.loading.value = true
        expect(composer.isMessageInputEnabled.value).toBe(true)
        composer.newMessage.value = 'yes, turn it on'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('yes, turn it on', '', [], { passed_card: 'call-1' })
        expect(composer.newMessage.value).toBe('')
    })

    it('sends a message held during the reply once a card shows: it answers the card', async () => {
        const cardWaiting = ref(false)
        const composer = setup({ cardWaiting })
        composer.beforeSend.mockReturnValue({ passed_card: 'call-1' })
        composer.socket.loading.value = true
        composer.newMessage.value = 'actually, wait'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
        cardWaiting.value = true
        await nextTick()
        expect(composer.socket.sendMessage).toHaveBeenCalledOnce()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('actually, wait', '', [], { passed_card: 'call-1' })
    })

    it('keeps the card and the message while the connection is down', async () => {
        const composer = setup({ cardWaiting: true })
        composer.socket.connectionStatus.value = 'connecting'
        composer.newMessage.value = 'actually, wait'
        await composer.sendMessage()
        expect(composer.beforeSend).not.toHaveBeenCalled()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
        expect(composer.newMessage.value).toBe('actually, wait')
        composer.socket.connectionStatus.value = 'connected'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledOnce()
    })

    it('drops the hold, keeping the text, when the chat ended meanwhile', async () => {
        const composer = setup()
        composer.socket.loading.value = true
        composer.newMessage.value = 'late'
        await composer.sendMessage()
        composer.socket.hasStartedChat.value = false
        composer.socket.loading.value = false
        await nextTick()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
        expect(composer.newMessage.value).toBe('late')
    })

    it('holds back a message that looks like a secret', async () => {
        const composer = setup()
        composer.newMessage.value = 'my card is 4111 1111 1111 1111'
        expect(composer.secretInMessage.value).toBe(true)
        await composer.sendMessage()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
    })

    it('says Connecting... until the socket is up', () => {
        const composer = setup()
        expect(composer.placeholderText.value).toBe('Type a message...')
        composer.socket.connectionStatus.value = 'connecting'
        expect(composer.placeholderText.value).toBe('Connecting...')
        expect(composer.isMessageInputEnabled.value).toBe(false)
    })

    it('authorizes with the typed email before the first message goes out', async () => {
        const composer = setup({ hasStartedChat: false, email: 'ada@example.com', collectEmail: true })
        composer.newMessage.value = 'hi'
        await composer.sendMessage()
        expect(composer.authorize).toHaveBeenCalledOnce()
        expect(composer.authorize.mock.invocationCallOrder[0])
            .toBeLessThan(composer.socket.sendMessage.mock.invocationCallOrder[0])
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('hi', 'ada@example.com', [], {})
    })

    it('does not authorize again once the chat has started', async () => {
        const composer = setup({ hasStartedChat: true, email: 'ada@example.com' })
        composer.newMessage.value = 'hi again'
        await composer.sendMessage()
        expect(composer.authorize).not.toHaveBeenCalled()
        expect(composer.socket.sendMessage).toHaveBeenCalledOnce()
    })

    it('sends the extra fields beforeSend returns, such as the host prompt', async () => {
        const composer = setup()
        composer.beforeSend.mockReturnValue({ host_prompt: 'Visitor is on the pricing page' })
        composer.newMessage.value = 'how much?'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith(
            'how much?', '', [], { host_prompt: 'Visitor is on the pricing page' })
    })

    it('hands the staged files, with their previews, to the message', async () => {
        const revoke = vi.fn()
        URL.revokeObjectURL = revoke
        const file = staged({ url: 'blob:preview' })
        const composer = setup({ attachments: [file] })
        composer.newMessage.value = 'see attached'
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('see attached', '', [file], {})
        // The message shows the preview, and what was uploaded is its own now
        expect(revoke).not.toHaveBeenCalled()
        expect(composer.clearFiles).not.toHaveBeenCalled()
        expect(composer.uploadedAttachments.value).toEqual([])
    })

    it('waits for a file that is still uploading', async () => {
        const composer = setup({ attachments: [staged({ filename: 'call.rec', progress: 0.4 })] })
        composer.newMessage.value = 'watch this'
        composer.isUploading.value = true
        await composer.sendMessage()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
        expect(composer.newMessage.value).toBe('watch this')

        composer.isUploading.value = false
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledOnce()
    })

    it('sends files on their own, with no text', async () => {
        const composer = setup({
            attachments: [staged()],
        })
        await composer.sendMessage()
        expect(composer.socket.sendMessage).toHaveBeenCalledOnce()
        expect(composer.socket.sendMessage.mock.calls[0][0]).toBe('')
    })

    it('keeps the text and files and skips afterSend when the send fails', async () => {
        const revoke = vi.fn()
        URL.revokeObjectURL = revoke
        const file = staged({ url: 'blob:a' })
        const composer = setup({ attachments: [file] })
        composer.socket.sendMessage.mockRejectedValue(new Error('socket closed'))
        composer.newMessage.value = 'please keep me'
        await expect(composer.sendMessage()).rejects.toThrow('socket closed')
        expect(composer.newMessage.value).toBe('please keep me')
        expect(composer.uploadedAttachments.value).toEqual([file])
        expect(revoke).not.toHaveBeenCalled()
        expect(composer.afterSend).not.toHaveBeenCalled()
    })

    it('does nothing for an empty message with no files', async () => {
        const composer = setup()
        composer.newMessage.value = '   '
        await composer.sendMessage()
        expect(composer.beforeSend).not.toHaveBeenCalled()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
        expect(composer.afterSend).not.toHaveBeenCalled()
    })

    it('sends on Enter but not on Shift+Enter', async () => {
        const composer = setup()
        composer.newMessage.value = 'line one'

        const shiftEnter = keyEvent(true)
        composer.handleKeyPress(shiftEnter)
        await nextTick()
        expect(shiftEnter.preventDefault).not.toHaveBeenCalled()
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()

        const enter = keyEvent(false)
        composer.handleKeyPress(enter)
        await nextTick()
        expect(enter.preventDefault).toHaveBeenCalledOnce()
        expect(enter.stopPropagation).toHaveBeenCalledOnce()
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('line one', '', [], {})
    })

    it('ignores a quick action while the box is closed', async () => {
        const composer = setup()
        composer.socket.connectionStatus.value = 'connecting'
        composer.newMessage.value = 'draft'
        composer.sendQuickAction('Track my order')
        await nextTick()
        expect(composer.newMessage.value).toBe('draft')
        expect(composer.socket.sendMessage).not.toHaveBeenCalled()
    })

    it('sends a quick action label through the normal send path', async () => {
        const composer = setup()
        composer.sendQuickAction('Track my order')
        await vi.waitFor(() => expect(composer.afterSend).toHaveBeenCalledOnce())
        expect(composer.socket.sendMessage).toHaveBeenCalledWith('Track my order', '', [], {})
        expect(composer.newMessage.value).toBe('')
    })

    describe('sendAside (a message of its own beside a draft)', () => {
        it('is a quick action when the box is empty', async () => {
            const composer = setup()
            await composer.sendAside('Talk to a human')
            await vi.waitFor(() => expect(composer.afterSend).toHaveBeenCalledOnce())
            expect(composer.socket.sendMessage).toHaveBeenCalledWith('Talk to a human', '', [], {})
        })

        it('leaves a typed draft and its files in the box', async () => {
            const file = { content: 'eA==', filename: 'a.png', type: 'image/png', size: 1 }
            const composer = setup({ attachments: [file] })
            composer.newMessage.value = 'half a sentence'
            await composer.sendAside('Talk to a human')
            expect(composer.socket.sendMessage).toHaveBeenCalledWith('Talk to a human', '', [], {})
            expect(composer.afterSend).toHaveBeenCalledOnce()
            expect(composer.newMessage.value).toBe('half a sentence')
            expect(composer.uploadedAttachments.value).toEqual([file])
        })

        it('goes out by itself while a file is still uploading', async () => {
            const composer = setup()
            composer.isUploading.value = true
            await composer.sendAside('Talk to a human')
            expect(composer.socket.sendMessage).toHaveBeenCalledWith('Talk to a human', '', [], {})
            expect(composer.newMessage.value).toBe('')
        })

        it('sends nothing beside a draft while a reply is coming', async () => {
            const composer = setup()
            composer.newMessage.value = 'half a sentence'
            composer.socket.loading.value = true
            await composer.sendAside('Talk to a human')
            expect(composer.socket.sendMessage).not.toHaveBeenCalled()
            expect(composer.newMessage.value).toBe('half a sentence')
        })

        it('authorizes first when the chat has not started and an email is typed', async () => {
            const composer = setup({ hasStartedChat: false, email: 'ada@example.com' })
            composer.newMessage.value = 'draft'
            await composer.sendAside('Talk to a human')
            expect(composer.authorize).toHaveBeenCalledOnce()
            expect(composer.socket.sendMessage).toHaveBeenCalledWith('Talk to a human', 'ada@example.com', [], {})
        })
    })

    it('lets the visitor keep typing while a reply is coming in', () => {
        const composer = setup()
        composer.socket.loading.value = true
        expect(composer.isMessageInputEnabled.value).toBe(false)
        expect(composer.canTypeMessage.value).toBe(true)
    })

    it('keeps the box closed until a valid email is typed', () => {
        const composer = setup({ hasStartedChat: false, collectEmail: true })
        expect(composer.isMessageInputEnabled.value).toBe(false)
        expect(composer.canTypeMessage.value).toBe(false)
        composer.emailInput.value = 'ada@example.com'
        expect(composer.isMessageInputEnabled.value).toBe(true)
    })

    it('opens the box for a workflow agent before an email is in', () => {
        const composer = setup({ hasStartedChat: false, collectEmail: true, workflowAgent: true })
        expect(composer.isMessageInputEnabled.value).toBe(true)
    })

    it('clearComposer empties the text and the staged files', () => {
        const composer = setup({
            attachments: [staged()],
        })
        composer.newMessage.value = 'half typed'
        composer.clearComposer()
        expect(composer.newMessage.value).toBe('')
        expect(composer.uploadedAttachments.value).toEqual([])
    })

    describe('holding a send for the email (redesigned panel)', () => {
        /** A panel composer whose email card is up (hold on), for a visitor with no email yet. */
        const holding = () => {
            const holdForEmail = ref(true)
            const askForEmail = vi.fn()
            const socket = {
                loading: ref(false),
                hasStartedChat: ref(false),
                connectionStatus: ref('connected'),
                sendMessage: vi.fn().mockResolvedValue(undefined),
            }
            const emailInput = ref('')
            const uploadedAttachments = ref<StagedFile[]>([])
            const composer = useComposer({
                socket,
                emailGate: { emailInput, shouldCollectEmail: ref(true) },
                hasConversationToken: ref(false),
                isAskAnythingStyle: ref(false),
                uploadedAttachments,
                clearFiles: vi.fn(),
                authorize: vi.fn().mockResolvedValue(true),
                beforeSend: vi.fn().mockReturnValue({}),
                afterSend: vi.fn(),
                isWorkflowAgent: () => false,
                holdForEmail,
                askForEmail,
            })
            return { ...composer, socket, holdForEmail, askForEmail, emailInput, uploadedAttachments }
        }

        it('keeps the box and suggestions usable while it waits for the email', () => {
            const c = holding()
            expect(c.isMessageInputEnabled.value).toBe(true)
            expect(c.canTypeMessage.value).toBe(true)
        })

        it('keeps the box usable through the reconnect that accepting the email causes', async () => {
            const c = holding()
            c.socket.connectionStatus.value = 'connecting'
            expect(c.canTypeMessage.value).toBe(true)
            c.newMessage.value = 'Hello'
            await c.sendMessage()
            expect(c.heldForEmail.value).toBe(true)
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
        })

        it('holds a typed message, keeps it in the box and asks for the email', async () => {
            const c = holding()
            c.newMessage.value = 'Where is my order?'
            await c.sendMessage()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
            expect(c.heldForEmail.value).toBe(true)
            expect(c.newMessage.value).toBe('Where is my order?')
            expect(c.askForEmail).toHaveBeenCalledTimes(1)
        })

        it('holds a suggestion and a page chip the same way', async () => {
            const c = holding()
            c.sendQuickAction('Track my order')
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
            expect(c.newMessage.value).toBe('Track my order')
            expect(c.heldForEmail.value).toBe(true)
        })

        it('holds however often the visitor presses send', async () => {
            const c = holding()
            c.newMessage.value = 'hello'
            for (let i = 0; i < 5; i++) await c.sendMessage()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
        })

        it('sends the held message once, by itself, when the email is in', async () => {
            const c = holding()
            c.newMessage.value = 'Where is my order?'
            await c.sendMessage()
            c.emailInput.value = 'ada@example.com'
            c.holdForEmail.value = false
            await nextTick()
            await Promise.resolve()
            expect(c.socket.sendMessage).toHaveBeenCalledTimes(1)
            expect(c.socket.sendMessage).toHaveBeenCalledWith('Where is my order?', 'ada@example.com', [], {})
            expect(c.heldForEmail.value).toBe(false)
        })

        it('sends nothing when the email is in but nothing was held', async () => {
            const c = holding()
            c.newMessage.value = 'just typed'
            c.holdForEmail.value = false
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
        })

        it('waits for the connection after the email is in, then sends', async () => {
            const c = holding()
            c.newMessage.value = 'hello'
            await c.sendMessage()
            // Accepting the email reconnects the socket with the visitor's token.
            c.socket.connectionStatus.value = 'connecting'
            c.holdForEmail.value = false
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
            expect(c.newMessage.value).toBe('hello')
            expect(c.heldForEmail.value).toBe(true)

            c.socket.connectionStatus.value = 'connected'
            await nextTick()
            await Promise.resolve()
            expect(c.socket.sendMessage).toHaveBeenCalledTimes(1)
            expect(c.socket.sendMessage.mock.calls[0][0]).toBe('hello')
        })

        it('keeps the held message in the box while the connection is down', async () => {
            const c = holding()
            c.newMessage.value = 'hello'
            await c.sendMessage()
            c.socket.connectionStatus.value = 'failed'
            c.holdForEmail.value = false
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
            expect(c.newMessage.value).toBe('hello')
        })

        it('forgets a held message when a new chat clears the box', async () => {
            const c = holding()
            c.newMessage.value = 'hello'
            await c.sendMessage()
            c.clearComposer()
            c.holdForEmail.value = false
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
            expect(c.heldForEmail.value).toBe(false)
        })

        it('still refuses a pasted secret before holding anything', async () => {
            const c = holding()
            c.newMessage.value = 'my password is hunter2'
            expect(c.secretInMessage.value).toBe(true)
            await c.sendMessage()
            expect(c.heldForEmail.value).toBe(false)
            expect(c.askForEmail).not.toHaveBeenCalled()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
        })

        it('ignores a suggestion while a typed message is held, so the typed one goes out', async () => {
            const c = holding()
            c.newMessage.value = 'My order 1042 never arrived'
            await c.sendMessage()
            c.sendQuickAction('Track my order')
            expect(c.newMessage.value).toBe('My order 1042 never arrived')
            c.holdForEmail.value = false
            await nextTick()
            await Promise.resolve()
            expect(c.socket.sendMessage).toHaveBeenCalledTimes(1)
            expect(c.socket.sendMessage.mock.calls[0][0]).toBe('My order 1042 never arrived')
        })

        it('lets go when the visitor clears the box', async () => {
            const c = holding()
            c.newMessage.value = 'hello'
            await c.sendMessage()
            c.newMessage.value = '  '
            await nextTick()
            expect(c.heldForEmail.value).toBe(false)
            c.holdForEmail.value = false
            await nextTick()
            expect(c.socket.sendMessage).not.toHaveBeenCalled()
        })

        it('holds files sent without text, and keeps holding while files remain', async () => {
            const c = holding()
            c.uploadedAttachments.value = [staged({ filename: 'note.txt', type: 'text/plain' })]
            await c.sendMessage()
            expect(c.heldForEmail.value).toBe(true)
            await nextTick()
            expect(c.heldForEmail.value).toBe(true)
            c.uploadedAttachments.value.splice(0, 1)
            await nextTick()
            expect(c.heldForEmail.value).toBe(false)
        })

        it('changes nothing for the classic widget, which passes no hold', () => {
            const c = setup({ hasStartedChat: false, collectEmail: true })
            // Classic keeps the box shut until the email is in.
            expect(c.isMessageInputEnabled.value).toBe(false)
        })
    })
})
