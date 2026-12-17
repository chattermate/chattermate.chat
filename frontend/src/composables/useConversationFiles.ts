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

import { ref, type Ref } from 'vue'
import FileUpload from '@/components/common/FileUpload.vue'
import { getApiUrl } from '@/config/api'
import type { ReplyFile } from '@/services/chat'
import type { ReplyDraft } from '@/composables/useReplySender'
import { buildAttachmentUrl } from '@/utils/avatars'

type Preview = NonNullable<ReplyDraft['previews']>[number]

/** An image shown from memory until the stored copy's link replaces it */
function previewUrl(file: ReplyFile): string {
  if (!file.content_type.startsWith('image/')) return ''
  const bytes = Uint8Array.from(atob(file.content), (c) => c.charCodeAt(0))
  return URL.createObjectURL(new Blob([bytes], { type: file.content_type }))
}

function previewOf(file: ReplyFile, index: number): Preview {
  return {
    // Negative: never a stored attachment's id
    id: -(index + 1),
    filename: file.filename,
    file_url: previewUrl(file),
    content_type: file.content_type,
    file_size: file.size,
  }
}

export function useConversationFiles(
  newMessage: Ref<string>,
  canSendMessage: Ref<boolean>,
  sendReply: (draft: ReplyDraft) => Promise<boolean>
) {
  // File upload refs
  const fileUploadRef = ref<InstanceType<typeof FileUpload> | null>(null)
  const uploadedFiles = ref<ReplyFile[]>([])

  // Handle file uploads
  const handleFilesUploaded = (files: ReplyFile[]) => {
    uploadedFiles.value = files
  }

  const handleFileUploadError = (error: string) => {
    console.error('File upload error:', error)
  }

  // Handle paste events for screenshots
  const handleChatPaste = (event: ClipboardEvent) => {
    if (fileUploadRef.value) {
      fileUploadRef.value.handlePaste(event)
    }
  }

  /** Sends the composer's text and files; true once the server has stored them */
  const handleSendMessageWithAttachments = async (): Promise<boolean> => {
    if (!newMessage.value.trim() && uploadedFiles.value.length === 0) return false
    if (!canSendMessage.value) return false

    const text = newMessage.value
    const files = uploadedFiles.value.map(({ content, filename, content_type, size }) => ({ content, filename, content_type, size }))
    // The composer clears at once: the reply stays in the thread, with
    // Retry, if it doesn't get there
    newMessage.value = ''
    fileUploadRef.value?.clearFiles()
    uploadedFiles.value = []
    return sendReply({ text, files, previews: files.map(previewOf) })
  }

  // Format file size for display
  const formatFileSize = (bytes: number): string => {
    if (bytes === 0) return '0 Bytes'
    const k = 1024
    const sizes = ['Bytes', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  // Check if attachment is an image
  const isImageAttachment = (contentType: string): boolean => {
    return contentType.startsWith('image/')
  }

  // Attachment links and image sources resolve the same way: see buildAttachmentUrl.
  const getDownloadUrl = (fileUrl: string | undefined | null): string =>
    buildAttachmentUrl(fileUrl, getApiUrl())
  const getImageUrl = getDownloadUrl

  return {
    fileUploadRef,
    uploadedFiles,
    handleFilesUploaded,
    handleFileUploadError,
    handleChatPaste,
    handleSendMessageWithAttachments,
    formatFileSize,
    isImageAttachment,
    getDownloadUrl,
    getImageUrl
  }
}
