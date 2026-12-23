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
import { describe, expect, it } from 'vitest'
import { acceptChatFiles, readChatFile } from '@/utils/chatFiles'

const MB = 1024 * 1024
const file = (name: string, bytes: number[] | string, type = '') =>
  new File([typeof bytes === 'string' ? bytes : new Uint8Array(bytes)], name, { type })
const sized = (name: string, size: number) => {
  const picked = file(name, 'x')
  Object.defineProperty(picked, 'size', { value: size })
  return picked
}
const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

describe('readChatFile', () => {
  it.each([
    ['shot.png', PNG, 'image/png'],
    ['SHOT.JPEG', [0xff, 0xd8, 0xff, 0xe1], 'image/jpeg'],
    ['pic.webp', 'RIFF1234WEBP', 'image/webp'],
    ['data.csv', 'a,b', 'text/csv'],
  ])('takes %s by its extension, whatever the browser calls it', async (name, bytes, type) => {
    expect(await readChatFile(file(name, bytes, 'application/octet-stream'))).toEqual({ type, uploadFirst: false })
  })

  it.each([
    ['page.html', '<script>'], ['drawing.svg', '<svg onload=alert(1)>'], ['run.exe', 'MZ'], ['noextension', 'x'],
    ['shot.png', '<svg>'], ['clip.rec', 'REC1'], ['shot.png.html', 'x'],
  ])('refuses %s', async (name, bytes) => {
    expect(await readChatFile(file(name, bytes, 'image/png'))).toEqual({ reason: 'type' })
  })

  it('limits each kind of file', async () => {
    expect(await readChatFile(sized('a.png', 5 * MB + 1))).toEqual({ reason: 'size', kind: 'image', limitMB: 5 })
    expect(await readChatFile(sized('a.pdf', 10 * MB + 1))).toEqual({ reason: 'size', kind: 'document', limitMB: 10 })
  })

  it('takes the kinds this installation adds, by their own limit, uploaded first', async () => {
    const kinds = [{ category: 'recordings', types: { '.rec': 'application/x-recording' }, max_bytes: 25 * MB }]
    expect(await readChatFile(file('Call.REC', 'REC1'), kinds)).toEqual({ type: 'application/x-recording', uploadFirst: true })
    expect(await readChatFile(sized('call.rec', 25 * MB + 1), kinds)).toEqual({ reason: 'size', kind: 'added', limitMB: 25 })
    expect(await readChatFile(file('page.html', '<script>'), kinds)).toEqual({ reason: 'type' })
    expect(acceptChatFiles(kinds)).toBe('image/*,.rec,.pdf,.doc,.docx,.xls,.xlsx,.txt,.csv')
  })

  it('offers images and documents in the picker', () => {
    expect(acceptChatFiles()).toBe('image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.csv')
  })
})
