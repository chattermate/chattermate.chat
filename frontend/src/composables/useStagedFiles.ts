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

import { computed, getCurrentScope, onScopeDispose, ref } from 'vue'
import { MAX_CHAT_FILES, isImageType, readChatFile, type AddedFileKind, type ChatFileProblem } from '@/utils/chatFiles'
import { compressImage } from '@/utils/imageCompression'

/** A file staged for the next message, with its in-memory preview */
export interface StagedFile {
  filename: string
  type: string
  size: number
  /** Shows the file before it is stored (blob URL) */
  url: string
  file_url: string
  /** base64, for a file that travels inside the message */
  content: string
  /** For a file uploaded on its own first: its id once that is done */
  upload_id?: number
  /** How much of it has been uploaded, 0 to 1, until it has */
  progress?: number
}

/** A staged file as a message carries it */
export type OutgoingFile = { filename: string; content_type: string; size: number }
  & ({ content: string } | { upload_id: number })

/** Where a file too large for a message is kept until it is sent */
export interface FileHolder {
  /** Uploads it and resolves to its id; rejects with an Error whose message says why not */
  hold: (file: File, onProgress: (done: number) => void, signal: AbortSignal) => Promise<number>
  drop: (uploadId: number) => Promise<unknown>
}

/** Why a picked file isn't staged, for the caller to put in its own words */
export type StagingProblem = ChatFileProblem
  | { reason: 'full' }
  | { reason: 'some'; left: number }
  | { reason: 'chosen' }
  | { reason: 'upload'; detail: string }

export const toOutgoingFile = ({ filename, type, size, upload_id, content }: StagedFile): OutgoingFile => ({
  filename, content_type: type, size, ...(upload_id === undefined ? { content } : { upload_id }),
})

function toBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve((reader.result as string).split(',')[1] ?? '')
    reader.onerror = () => reject(new Error('Failed to read file'))
    reader.readAsDataURL(file)
  })
}

/** The files a composer will send: picked, checked, and made ready */
export function useStagedFiles(
  holder: FileHolder,
  onProblem: (problem: StagingProblem, filename: string) => void,
  addedKinds: () => readonly AddedFileKind[],
) {
  const files = ref<StagedFile[]>([])
  const uploading = computed(() => files.value.some((file) => file.progress !== undefined))
  const uploads = new Map<string, AbortController>()

  const forget = (staged: StagedFile) => {
    files.value = files.value.filter((file) => file !== staged)
    if (staged.url) URL.revokeObjectURL(staged.url)
  }

  /** The staged file as the composer shows it; none when others took the last
   * place while this one was made ready */
  const place = (file: Omit<StagedFile, 'file_url'>): StagedFile | null => {
    if (files.value.length >= MAX_CHAT_FILES) {
      if (file.url) URL.revokeObjectURL(file.url)
      onProblem({ reason: 'full' }, file.filename)
      return null
    }
    files.value.push({ ...file, file_url: file.url })
    return files.value[files.value.length - 1]
  }

  const uploadFirst = async (file: File, type: string) => {
    const url = URL.createObjectURL(file)
    const staged = place({ filename: file.name, type, size: file.size, url, content: '', progress: 0 })
    if (!staged) return
    const upload = new AbortController()
    uploads.set(url, upload)
    try {
      // Named by its extension: a browser may call it something else
      const typed = file.type === type ? file : new File([file], file.name, { type })
      const id = await holder.hold(typed, (done) => { staged.progress = done }, upload.signal)
      if (upload.signal.aborted) {
        void holder.drop(id).catch(() => {})
        return
      }
      staged.upload_id = id
      staged.progress = undefined
    } catch (error) {
      if (upload.signal.aborted) return
      forget(staged)
      onProblem({ reason: 'upload', detail: error instanceof Error ? error.message : '' }, file.name)
    } finally {
      uploads.delete(url)
    }
  }

  const stage = async (file: File) => {
    if (files.value.some((staged) => staged.filename === file.name)) {
      onProblem({ reason: 'chosen' }, file.name)
      return
    }
    const read = await readChatFile(file, addedKinds())
    if ('reason' in read) {
      onProblem(read, file.name)
      return
    }
    if (read.uploadFirst) {
      // Its upload goes on while the next file is staged
      void uploadFirst(file, read.type)
      return
    }
    const shown = isImageType(read.type)
    const blob = shown ? await compressImage(file, read.type) : file
    const content = await toBase64(blob)
    const url = shown ? URL.createObjectURL(blob) : ''
    place({ filename: file.name, type: read.type, size: blob.size, url, content })
  }

  /** Stage picked, dropped or pasted files */
  const add = async (picked: File[]) => {
    if (!picked.length) return
    const left = MAX_CHAT_FILES - files.value.length
    if (left <= 0) {
      onProblem({ reason: 'full' }, picked[0].name)
      return
    }
    if (picked.length > left) onProblem({ reason: 'some', left }, picked[left].name)
    for (const file of picked.slice(0, left)) {
      try {
        await stage(file)
      } catch (error) {
        console.error('File read error:', error)
        onProblem({ reason: 'upload', detail: '' }, file.name)
      }
    }
  }

  /** Take one back, wherever it has got to */
  const remove = (index: number) => {
    const staged = files.value[index]
    if (!staged) return
    uploads.get(staged.url)?.abort()
    if (staged.upload_id !== undefined) void holder.drop(staged.upload_id).catch(() => {})
    forget(staged)
  }

  const clear = () => {
    while (files.value.length) remove(0)
  }

  // Left unsent with the composer: nothing will send them now
  if (getCurrentScope()) onScopeDispose(clear)

  /** Hand the files to a message, their previews with them */
  const take = (): StagedFile[] => {
    const taken = files.value
    files.value = []
    return taken
  }

  return { files, uploading, add, remove, clear, take }
}

/** The files in a paste or drop, if any */
export const filesIn = (items: DataTransferItemList | null | undefined): File[] =>
  Array.from(items ?? []).flatMap((item) => (item.kind === 'file' ? item.getAsFile() ?? [] : []))
