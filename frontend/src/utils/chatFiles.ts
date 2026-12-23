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

/**
 * The files a chat message can carry, for the widget and the inbox alike. The
 * server decides (backend file_upload_service.py); these checks only say so
 * before anything is sent.
 */

/** Per message, staged in either composer */
export const MAX_CHAT_FILES = 3

const MB = 1024 * 1024

/** A kind of file this installation takes besides the usual ones, as the server
 * describes it. One is too large to go inside a message, so it is uploaded first. */
export interface AddedFileKind {
  category: string
  /** Extension (".xyz") to MIME type */
  types: Record<string, string>
  max_bytes: number
}

type UsualKind = 'image' | 'document'

const SIZE_LIMITS: Record<UsualKind, number> = { image: 5 * MB, document: 10 * MB }

const startsWith = (...prefixes: number[][]) => (bytes: Uint8Array): boolean =>
  prefixes.some((prefix) => prefix.every((byte, i) => bytes[i] === byte))

const textAt = (bytes: Uint8Array, start: number, length: number): string =>
  String.fromCharCode(...bytes.slice(start, start + length))

const isWebp = (bytes: Uint8Array) => textAt(bytes, 0, 4) === 'RIFF' && textAt(bytes, 8, 4) === 'WEBP'
const isPdf = startsWith([0x25, 0x50, 0x44, 0x46, 0x2d])
const isJpeg = startsWith([0xff, 0xd8, 0xff])
const isPng = startsWith([0x89, 0x50, 0x4e, 0x47])
const isGif = startsWith([0x47, 0x49, 0x46, 0x38])
// Office files are ZIP archives; the older ones are OLE containers
const isOffice = startsWith([0x50, 0x4b], [0xd0, 0xcf])

interface ChatFileType {
  type: string
  /** Whether the file's first bytes fit the type; text has nothing to check */
  opens?: (bytes: Uint8Array) => boolean
}

const JPEG: ChatFileType = { type: 'image/jpeg', opens: isJpeg }

const TYPES_BY_EXTENSION: Record<string, ChatFileType> = {
  jpg: JPEG,
  jpeg: JPEG,
  png: { type: 'image/png', opens: isPng },
  gif: { type: 'image/gif', opens: isGif },
  webp: { type: 'image/webp', opens: isWebp },
  pdf: { type: 'application/pdf', opens: isPdf },
  doc: { type: 'application/msword', opens: isOffice },
  docx: { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', opens: isOffice },
  xls: { type: 'application/vnd.ms-excel', opens: isOffice },
  xlsx: { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', opens: isOffice },
  txt: { type: 'text/plain' },
  csv: { type: 'text/csv' },
}
const HEAD_BYTES = 16

/** For a file input's `accept` */
export const acceptChatFiles = (added: readonly AddedFileKind[] = []): string => ['image/*',
  ...added.flatMap((kind) => Object.keys(kind.types)),
  ...Object.keys(TYPES_BY_EXTENSION)
    .filter((extension) => !TYPES_BY_EXTENSION[extension].type.startsWith('image/'))
    .map((extension) => `.${extension}`)].join(',')

export const isImageType = (type: string | null | undefined): boolean => !!type?.startsWith('image/')

/** What stops a picked file, for the caller to put in its own words */
export type ChatFileProblem =
  | { reason: 'type' }
  | { reason: 'size'; kind: UsualKind | 'added'; limitMB: number }

export interface ReadChatFile {
  type: string
  /** Uploaded on its own before the message, not carried in it */
  uploadFirst: boolean
}

/**
 * The picked file's type, or what stops it. The type follows the extension: the
 * server holds the two to match, and a browser may not know a type (a .csv on
 * Windows comes as a spreadsheet, or as nothing).
 */
export async function readChatFile(
  file: File, added: readonly AddedFileKind[] = [],
): Promise<ReadChatFile | ChatFileProblem> {
  const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
  const addedKind = added.find((kind) => `.${extension}` in kind.types)
  if (addedKind) {
    if (file.size > addedKind.max_bytes) return { reason: 'size', kind: 'added', limitMB: addedKind.max_bytes / MB }
    return { type: addedKind.types[`.${extension}`], uploadFirst: true }
  }
  const known = TYPES_BY_EXTENSION[extension]
  if (!known) return { reason: 'type' }
  const kind: UsualKind = isImageType(known.type) ? 'image' : 'document'
  if (file.size > SIZE_LIMITS[kind]) return { reason: 'size', kind, limitMB: SIZE_LIMITS[kind] / MB }
  if (known.opens && !known.opens(new Uint8Array(await file.slice(0, HEAD_BYTES).arrayBuffer()))) {
    return { reason: 'type' }
  }
  return { type: known.type, uploadFirst: false }
}
