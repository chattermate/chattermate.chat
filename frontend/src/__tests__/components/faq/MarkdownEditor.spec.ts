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
import { flushPromises, mount } from '@vue/test-utils'

const uploadImage = vi.hoisted(() => vi.fn())
const toastError = vi.hoisted(() => vi.fn())
vi.mock('@/services/faq', () => ({ faqService: { uploadImage } }))
vi.mock('vue-sonner', () => ({ toast: { error: toastError, success: vi.fn() } }))

import MarkdownEditor from '@/components/faq/MarkdownEditor.vue'

const file = new File(['x'], 'shot.png', { type: 'image/png' })
const editor = (props = {}) => mount(MarkdownEditor, {
  props: { modelValue: '', ...props }, global: { stubs: { 'font-awesome-icon': true } },
})
const paste = async (wrapper: ReturnType<typeof editor>, files: File[]) => {
  const event = Object.assign(new Event('paste', { cancelable: true }), { clipboardData: { files } })
  wrapper.find('textarea').element.dispatchEvent(event)
  await flushPromises()
  return event
}
const written = (wrapper: ReturnType<typeof editor>) => wrapper.emitted<[string]>('update:modelValue')?.at(-1)?.[0]

describe('images in the Markdown editor', () => {
  beforeEach(() => vi.clearAllMocks())

  it('stores a pasted image with the help center by default', async () => {
    uploadImage.mockResolvedValue('/uploads/shot.png')
    const wrapper = editor()
    expect((await paste(wrapper, [file])).defaultPrevented).toBe(true)
    expect(written(wrapper)).toContain('](/uploads/shot.png)')
  })

  it('stores it where the page says', async () => {
    const upload = vi.fn().mockResolvedValue('ticket-media:1')
    const wrapper = editor({ upload })
    await paste(wrapper, [file])
    expect(uploadImage).not.toHaveBeenCalled()
    expect(written(wrapper)).toContain('](ticket-media:1)')
  })

  it('leaves pasted text to the browser', async () => {
    const wrapper = editor()
    expect((await paste(wrapper, [])).defaultPrevented).toBe(false)
    expect(uploadImage).not.toHaveBeenCalled()
  })

  it('says why an image was refused', async () => {
    const wrapper = editor({ upload: vi.fn().mockRejectedValue(new Error('Images up to 5 MB')) })
    await paste(wrapper, [file])
    expect(toastError).toHaveBeenCalledWith('Images up to 5 MB')
    expect(written(wrapper)).toBeUndefined()
  })
})
