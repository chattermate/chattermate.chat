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

import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import { useFeatureLock } from '@/composables/useFeatureLock'

export interface AttachmentCategory {
  /** As the server names it in allowed_attachment_types */
  value: string
  label: string
}

const USUAL: AttachmentCategory[] = [
  { value: 'images', label: 'Images' },
  { value: 'documents', label: 'PDF Documents' },
  { value: 'office', label: 'Office Files' },
  { value: 'text', label: 'Text Files' },
]
const VIDEOS: AttachmentCategory = { value: 'videos', label: 'Videos' }

/**
 * The kinds of file an agent can let customers send. A saved list of null (or
 * empty) allows them all, whatever the plan has now or later.
 */
export function useAttachmentCategories() {
  const { hasEnterpriseModule } = useEnterpriseFeatures()
  const videosLocked = useFeatureLock().isLocked('chat-videos')
  const categories = hasEnterpriseModule && !videosLocked ? [...USUAL, VIDEOS] : USUAL

  const isAllowed = (saved: string[] | null, category: string): boolean =>
    !saved?.length || saved.includes(category)

  /** The list to save once a category is switched; undefined when none would be left. A
   * locked category in the list stays there for when the plan has it again. */
  const switched = (saved: string[] | null, category: string): string[] | null | undefined => {
    const current = saved?.length ? saved : categories.map(({ value }) => value)
    const next = current.includes(category)
      ? current.filter((value) => value !== category) : [...current, category]
    const on = categories.filter(({ value }) => next.includes(value)).length
    if (!on) return undefined
    return on === categories.length ? null : next
  }

  return { categories, videosLocked, isAllowed, switched }
}
