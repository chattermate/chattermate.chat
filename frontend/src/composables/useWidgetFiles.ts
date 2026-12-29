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

import { ref } from 'vue'
import { resolveWidgetUploadUrl } from '../webclient/widget-env'
import { PANEL_COPY } from '../webclient/copy'
import { addedFileKinds, visitorFiles, type VisitorConversation } from '../webclient/visitor-files'
import { MAX_CHAT_FILES, isImageType } from '../utils/chatFiles'
import { filesIn, useStagedFiles, type StagingProblem } from './useStagedFiles'

/** The file shown in the preview modal. */
export interface PreviewFile {
  url: string
  filename: string
  type: string
  file_url?: string
  size?: number
}

// Kept while the preview fades out
const PREVIEW_FADE_MS = 300

function problemText(problem: StagingProblem, filename: string): string {
  switch (problem.reason) {
    case 'full': return PANEL_COPY.filesMax(MAX_CHAT_FILES)
    case 'some': return PANEL_COPY.filesLeft(problem.left, MAX_CHAT_FILES)
    case 'chosen': return PANEL_COPY.fileChosen(filename)
    case 'type': return PANEL_COPY.fileNotAllowed(filename)
    case 'size': {
      const tooLarge = { image: PANEL_COPY.imageTooLarge, document: PANEL_COPY.documentTooLarge, added: PANEL_COPY.fileTooLarge }
      return tooLarge[problem.kind](filename, problem.limitMB)
    }
    case 'upload': return problem.detail || PANEL_COPY.fileNotUploaded(filename)
  }
}

// The view owns the file input (and opening the picker); this is the files' state.
export function useWidgetFiles(conversation: VisitorConversation) {
  /** Why the last picked file isn't there, until another is picked */
  const fileProblem = ref('')
  const staged = useStagedFiles(visitorFiles(conversation), (problem, filename) => {
    fileProblem.value = problemText(problem, filename)
  }, addedFileKinds)
  const uploadFiles = (files: File[]): Promise<void> => {
    if (files.length) fileProblem.value = ''
    return staged.add(files)
  }

  const previewModal = ref(false)
  const previewFile = ref<PreviewFile | null>(null)

  // Format file size for display
  const formatFileSize = (bytes: number): string => {
    const sizes = PANEL_COPY.fileUnits
    if (bytes === 0) return `0 ${sizes[0]}`
    const k = 1024
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  // Blob previews and absolute S3 URLs pass through; local paths already carry
  // the /api/v1 prefix, so they resolve against the API origin.
  const getDownloadUrl = (fileUrl: string | undefined | null): string =>
    fileUrl ? resolveWidgetUploadUrl(fileUrl) : ''
  const getPreviewUrl = (file: { url: string; file_url?: string }): string => getDownloadUrl(file.file_url || file.url)

  const handleFileSelect = async (event: Event) => {
    const target = event.target as HTMLInputElement
    const picked = Array.from(target.files ?? [])
    // Reset at once, so the same file can be picked again
    target.value = ''
    await uploadFiles(picked)
  }

  const handleDrop = async (event: DragEvent) => {
    event.preventDefault()
    await uploadFiles(Array.from(event.dataTransfer?.files ?? []))
  }
  const handleDragOver = (event: DragEvent) => event.preventDefault()
  const handleDragLeave = (event: DragEvent) => event.preventDefault()
  const handlePaste = (event: ClipboardEvent): Promise<void> => uploadFiles(filesIn(event.clipboardData?.items))

  const removeAttachment = (index: number) => {
    fileProblem.value = ''
    staged.remove(index)
  }

  const openPreview = (file: PreviewFile) => {
    previewFile.value = file
    previewModal.value = true
  }

  const closePreview = () => {
    previewModal.value = false
    // Don't clear previewFile immediately to allow smooth transition
    setTimeout(() => {
      previewFile.value = null
    }, PREVIEW_FADE_MS)
  }

  return {
    uploadedAttachments: staged.files,
    isUploading: staged.uploading,
    clearFiles: staged.clear,
    fileProblem,
    previewModal,
    previewFile,
    formatFileSize,
    isImage: isImageType,
    getDownloadUrl,
    getPreviewUrl,
    handleFileSelect,
    handleDrop,
    handleDragOver,
    handleDragLeave,
    handlePaste,
    removeAttachment,
    openPreview,
    closePreview,
  }
}
