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

import type { Ref } from 'vue'
import { toast } from 'vue-sonner'
import { getApiUrl } from '@/config/api'
import { chatService } from '@/services/chat'
import type { ReplyDraft } from '@/composables/useReplySender'
import { filesIn, toOutgoingFile, useStagedFiles, type StagedFile, type StagingProblem } from '@/composables/useStagedFiles'
import { apiErrorMessage } from '@/utils/apiError'
import { buildAttachmentUrl } from '@/utils/avatars'
import { MAX_CHAT_FILES, type AddedFileKind } from '@/utils/chatFiles'

type Preview = NonNullable<ReplyDraft['previews']>[number]

/** Shown from memory until the stored copy's link replaces it */
function previewOf(file: StagedFile, index: number): Preview {
  return {
    // Negative: never a stored attachment's id
    id: -(index + 1),
    filename: file.filename,
    file_url: file.url,
    content_type: file.type,
    file_size: file.size,
  }
}

/** "MP4, WEBM or MOV" */
function extensionsOf(kinds: readonly AddedFileKind[]): string {
  const names = kinds.flatMap((kind) => Object.keys(kind.types)).map((extension) => extension.slice(1).toUpperCase())
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}` : names.join('')
}

function problemText(problem: StagingProblem, filename: string, addedKinds: readonly AddedFileKind[]): string {
  switch (problem.reason) {
    case 'full': return `You can send up to ${MAX_CHAT_FILES} files at a time.`
    case 'some': return `Only ${problem.left} more can be added. You can send up to ${MAX_CHAT_FILES} files at a time.`
    case 'chosen': return `${filename} is already added.`
    case 'type': {
      const added = addedKinds.length ? ` ${extensionsOf(addedKinds)} files work too.` : ''
      return `${filename} can't be sent. Use an image, a PDF, an Office file or a text file.${added}`
    }
    case 'size': {
      const what = problem.kind === 'added' ? '' : ` for ${problem.kind}s`
      return `${filename} is too large. The limit${what} is ${problem.limitMB} MB.`
    }
    case 'upload': return problem.detail || `${filename} could not be uploaded. Try again.`
  }
}

/** The files of the reply being written, and sending it with them */
export function useConversationFiles(
  newMessage: Ref<string>,
  canSendMessage: Ref<boolean>,
  sendReply: (draft: ReplyDraft) => Promise<boolean>,
  sessionId: () => string,
  addedKinds: () => readonly AddedFileKind[],
) {
  const staged = useStagedFiles({
    hold: async (file, onProgress, signal) => {
      try {
        return await chatService.holdReplyFile(sessionId(), file, onProgress, signal)
      } catch (error) {
        throw new Error(apiErrorMessage(error, ''))
      }
    },
    drop: (uploadId) => chatService.dropReplyFile(sessionId(), uploadId),
  }, (problem, filename) => toast.error(problemText(problem, filename, addedKinds())), addedKinds)

  /** A pasted screenshot is attached; pasted text goes in the box as usual */
  const handleChatPaste = (event: ClipboardEvent) => {
    const files = canSendMessage.value ? filesIn(event.clipboardData?.items) : []
    if (!files.length) return
    event.preventDefault()
    void staged.add(files)
  }

  /** Sends the composer's text and files; true once the server has stored them */
  const handleSendMessageWithAttachments = async (): Promise<boolean> => {
    if (!newMessage.value.trim() && !staged.files.value.length) return false
    if (!canSendMessage.value || staged.uploading.value) return false

    const text = newMessage.value
    // The composer clears at once: the reply stays in the thread, with
    // Retry, if it doesn't get there
    newMessage.value = ''
    const files = staged.take()
    return sendReply({ text, files: files.map(toOutgoingFile), previews: files.map(previewOf) })
  }

  // Format file size for display
  const formatFileSize = (bytes: number): string => {
    if (bytes === 0) return '0 Bytes'
    const k = 1024
    const sizes = ['Bytes', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  // Attachment links and image sources resolve the same way: see buildAttachmentUrl.
  const getDownloadUrl = (fileUrl: string | undefined | null): string =>
    buildAttachmentUrl(fileUrl, getApiUrl())

  return {
    stagedFiles: staged.files,
    uploading: staged.uploading,
    addFiles: staged.add,
    removeFile: staged.remove,
    handleChatPaste,
    handleSendMessageWithAttachments,
    formatFileSize,
    getDownloadUrl,
  }
}
