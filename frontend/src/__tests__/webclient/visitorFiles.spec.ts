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
import { addedFileKinds, visitorFiles } from '@/webclient/visitor-files'

/** The request a visitor's large file is uploaded with. */

class FakeRequest {
    static last: FakeRequest
    upload: { onprogress?: (event: { lengthComputable: boolean; loaded: number; total: number }) => void } = {}
    headers: Record<string, string> = {}
    status = 0
    responseText = ''
    url = ''
    body?: FormData
    onload?: () => void
    onerror?: () => void
    onabort?: () => void
    constructor() { FakeRequest.last = this }
    open(_method: string, url: string) { this.url = url }
    setRequestHeader(name: string, value: string) { this.headers[name] = value }
    send(body: FormData) { this.body = body }
    abort() { this.onabort?.() }
    answer(status: number, body: string) { this.status = status; this.responseText = body; this.onload?.() }
}

const holder = () => visitorFiles({ widgetId: () => 'w1', sessionId: () => 's 1', token: () => 'jwt' })
const recording = new File(['x'], 'call.rec', { type: 'application/x-recording' })

beforeEach(() => vi.stubGlobal('XMLHttpRequest', FakeRequest))
afterEach(() => vi.unstubAllGlobals())

describe('visitorFiles', () => {
    it('uploads to the conversation as its visitor, and resolves to the id', async () => {
        const progress = vi.fn()
        const held = holder().hold(recording, progress, new AbortController().signal)
        const request = FakeRequest.last
        expect(request.url).toMatch(/\/widgets\/w1\/files\?session_id=s%201$/)
        // The token never goes in the address
        expect(request.url).not.toContain('jwt')
        expect(request.headers.Authorization).toBe('Bearer jwt')
        expect((request.body!.get('file') as File).name).toBe('call.rec')
        request.upload.onprogress!({ lengthComputable: true, loaded: 1, total: 4 })
        expect(progress).toHaveBeenCalledWith(0.25)
        request.answer(201, '{"id": 5}')
        await expect(held).resolves.toBe(5)
    })

    it.each([
        [422, '{"detail": "That file is off."}', 'That file is off.'],
        [422, '{"detail": [{"msg": "x"}]}', ''],
        [413, '<html>Too large</html>', ''],
    ])('rejects a %s with what the server says, if it is a sentence', async (status, body, message) => {
        const held = holder().hold(recording, vi.fn(), new AbortController().signal)
        FakeRequest.last.answer(status, body)
        await expect(held).rejects.toThrow(new Error(message))
    })

    it('stops when told to', async () => {
        const stop = new AbortController()
        const held = holder().hold(recording, vi.fn(), stop.signal)
        stop.abort()
        await expect(held).rejects.toThrow()
    })
})

describe('addedFileKinds', () => {
    afterEach(() => { delete window.__INITIAL_DATA__ })

    it('is what the start-up data says, or nothing', () => {
        expect(addedFileKinds()).toEqual([])
        const kinds = [{ category: 'recordings', types: { '.rec': 'application/x-recording' }, max_bytes: 1024 }]
        window.__INITIAL_DATA__ = { fileKinds: kinds } as unknown as Window['__INITIAL_DATA__']
        expect(addedFileKinds()).toEqual(kinds)
    })
})
