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

import { beforeEach, describe, expect, it, vi } from 'vitest'

const state = vi.hoisted(() => ({ hasEnterpriseModule: false, locked: false }))
vi.mock('@/composables/useEnterpriseFeatures', () => ({ useEnterpriseFeatures: () => state }))
vi.mock('@/composables/useFeatureLock', () => ({ useFeatureLock: () => ({ isLocked: () => state.locked }) }))

import { useAttachmentCategories } from '@/composables/useAttachmentCategories'

const USUAL = ['images', 'documents', 'office', 'text']
const values = () => useAttachmentCategories().categories.map(({ value }) => value)

beforeEach(() => Object.assign(state, { hasEnterpriseModule: true, locked: false }))

describe('the kinds of file customers may send', () => {
  it('has videos where the plan does', () => {
    expect(values()).toEqual([...USUAL, 'videos'])
    state.locked = true
    expect(values()).toEqual(USUAL)
    expect(useAttachmentCategories().videosLocked).toBe(true)
    Object.assign(state, { hasEnterpriseModule: false, locked: false })
    expect(values()).toEqual(USUAL)
  })

  it('counts nothing saved as everything allowed', () => {
    const { isAllowed, switched } = useAttachmentCategories()
    expect([isAllowed(null, 'videos'), isAllowed([], 'images'), isAllowed(['images'], 'videos')]).toEqual([true, true, false])
    expect(switched(null, 'videos')).toEqual(USUAL)
    expect(switched(USUAL, 'videos')).toBeNull()
  })

  it('keeps videos in a saved list while the plan lacks them', () => {
    state.locked = true
    const { switched } = useAttachmentCategories()
    expect(switched(['images', 'text', 'videos'], 'text')).toEqual(['images', 'videos'])
    // Videos alone would leave customers nothing they can send
    expect(switched(['images', 'videos'], 'images')).toBeUndefined()
    expect(switched(['images', 'documents', 'office'], 'text')).toBeNull()
  })
})
