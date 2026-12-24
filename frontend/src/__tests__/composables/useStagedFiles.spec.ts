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

import '@/__tests__/blobBytes'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import { toOutgoingFile, useStagedFiles, type FileHolder } from '@/composables/useStagedFiles'

const RECORDINGS = [{ category: 'recordings', types: { '.rec': 'application/x-recording' }, max_bytes: 1024 }]
const recording = (name = 'call.rec', type = 'application/x-recording') => new File(['REC1'], name, { type })
const text = (name: string) => new File(['hello'], name, { type: 'text/plain' })

const setup = (hold: FileHolder['hold'] = vi.fn().mockResolvedValue(7)) => {
  const holder = { hold: vi.fn(hold), drop: vi.fn().mockResolvedValue(undefined) }
  const onProblem = vi.fn()
  return { holder, onProblem, ...useStagedFiles(holder, onProblem, () => RECORDINGS) }
}

/** A hold that finishes when told to */
const pendingHold = () => {
  const calls: Array<{ resolve: (id: number) => void; reject: (e: Error) => void; progress: (n: number) => void; signal: AbortSignal; file: File }> = []
  const hold: FileHolder['hold'] = (file, progress, signal) =>
    new Promise((resolve, reject) => { calls.push({ resolve, reject, progress, signal, file }) })
  return { calls, hold }
}

let revoke: ReturnType<typeof vi.fn>
beforeEach(() => {
  let n = 0
  URL.createObjectURL = vi.fn(() => `blob:${++n}`)
  URL.revokeObjectURL = revoke = vi.fn()
})

describe('files staged for a message', () => {
  it('puts a document inside the message', async () => {
    const s = setup()
    await s.add([text('note.txt')])
    expect(s.files.value.map(toOutgoingFile)).toEqual([
      { filename: 'note.txt', content_type: 'text/plain', size: 5, content: btoa('hello') }])
    expect(s.holder.hold).not.toHaveBeenCalled()
  })

  it('uploads a large file on its own, showing how far it is', async () => {
    const { calls, hold } = pendingHold()
    const s = setup(hold)
    // A browser may give it no type; the server is told what its name says
    await s.add([recording('call.rec', '')])
    expect(calls[0].file.type).toBe('application/x-recording')
    calls[0].progress(0.5)
    expect(s.files.value[0].progress).toBe(0.5)
    expect(s.uploading.value).toBe(true)

    calls[0].resolve(7)
    await vi.waitFor(() => expect(s.uploading.value).toBe(false))
    expect(s.files.value.map(toOutgoingFile)).toEqual([
      { filename: 'call.rec', content_type: 'application/x-recording', size: 4, upload_id: 7 }])
  })

  it('drops a large file whose upload fails, and says so', async () => {
    const s = setup(vi.fn().mockRejectedValue(new Error('Too large')))
    await s.add([recording()])
    await vi.waitFor(() => expect(s.onProblem).toHaveBeenCalledWith({ reason: 'upload', detail: 'Too large' }, 'call.rec'))
    expect(s.files.value).toEqual([])
    expect(revoke).toHaveBeenCalledTimes(1)
  })

  it('stops the upload of a large file taken back, without calling it a failure', async () => {
    const { calls, hold } = pendingHold()
    const s = setup(hold)
    await s.add([recording()])
    s.remove(0)
    expect(calls[0].signal.aborted).toBe(true)
    calls[0].reject(new Error('aborted'))
    await Promise.resolve()
    expect(s.files.value).toEqual([])
    expect(s.onProblem).not.toHaveBeenCalled()
  })

  it('deletes a large file taken back just as its upload finished', async () => {
    const { calls, hold } = pendingHold()
    const s = setup(hold)
    await s.add([recording()])
    s.remove(0)
    calls[0].resolve(9)
    await vi.waitFor(() => expect(s.holder.drop).toHaveBeenCalledWith(9))
  })

  it('deletes an uploaded file when it is taken back or left unsent, not when it is sent', async () => {
    const s = setup()
    await s.add([recording()])
    await vi.waitFor(() => expect(s.uploading.value).toBe(false))
    s.remove(0)
    expect(s.holder.drop).toHaveBeenCalledExactlyOnceWith(7)

    const scope = effectScope()
    const left = scope.run(() => setup())!
    await left.add([recording()])
    await vi.waitFor(() => expect(left.uploading.value).toBe(false))
    scope.stop()
    expect(left.holder.drop).toHaveBeenCalledWith(7)

    const sentScope = effectScope()
    const sent = sentScope.run(() => setup())!
    await sent.add([recording()])
    await vi.waitFor(() => expect(sent.uploading.value).toBe(false))
    revoke.mockClear()
    expect(sent.take()).toHaveLength(1)
    sentScope.stop()
    expect(sent.holder.drop).not.toHaveBeenCalled()
    expect(revoke).not.toHaveBeenCalled()
  })

  it('takes three files at most, also when they are added at once', async () => {
    const s = setup()
    await s.add(['a.txt', 'b.txt', 'c.txt', 'd.txt'].map(text))
    expect(s.files.value).toHaveLength(3)
    expect(s.onProblem).toHaveBeenCalledWith({ reason: 'some', left: 3 }, 'd.txt')
    await s.add([text('e.txt')])
    expect(s.onProblem).toHaveBeenLastCalledWith({ reason: 'full' }, 'e.txt')

    const racing = setup()
    await Promise.all([racing.add([text('a.txt'), text('b.txt')]), racing.add([text('c.txt'), text('d.txt')])])
    expect(racing.files.value).toHaveLength(3)
  })

  it('refuses a type it does not take, and the same file twice', async () => {
    const s = setup()
    await s.add([new File(['<script>'], 'page.html', { type: 'application/x-recording' })])
    expect(s.onProblem).toHaveBeenLastCalledWith({ reason: 'type' }, 'page.html')
    await s.add([text('a.txt')])
    await s.add([text('a.txt')])
    expect(s.onProblem).toHaveBeenLastCalledWith({ reason: 'chosen' }, 'a.txt')
    expect(s.files.value).toHaveLength(1)
  })
})
