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

vi.mock('@/services/firebase', () => ({ messaging: {}, requestNotificationPermission: vi.fn() }))
const toastError = vi.hoisted(() => vi.fn())
vi.mock('vue-sonner', () => ({ toast: { error: toastError, success: vi.fn() } }))
vi.mock('@/services/faq', () => ({
  faqService: { uploadImage: vi.fn(), previewArticle: vi.fn() },
}))

import MarkdownEditor from '@/components/faq/MarkdownEditor.vue'
import { faqService } from '@/services/faq'

const previewArticle = vi.mocked(faqService.previewArticle)
const uploadImage = vi.mocked(faqService.uploadImage)

function mountEditor(modelValue = 'Before after') {
  const wrapper = mount(MarkdownEditor, {
    props: { modelValue, 'onUpdate:modelValue': (value: string) => wrapper.setProps({ modelValue: value }) },
    global: { stubs: { teleport: true } },
    attachTo: document.body,
  })
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  document.body.innerHTML = ''
})

describe('Preview', () => {
  const openPreview = async (wrapper: ReturnType<typeof mountEditor>) => {
    await wrapper.findAll('.md-mode')[1].trigger('click')
    await flushPromises()
  }

  it('shows the article the server rendered, sanitized once more', async () => {
    previewArticle.mockResolvedValue(
      '<p>Hi</p><iframe src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"></iframe><iframe src="https://evil.test"></iframe>',
    )
    const wrapper = mountEditor('Hi')
    await openPreview(wrapper)
    expect(previewArticle).toHaveBeenCalledWith('Hi', expect.any(AbortSignal))
    const frames = wrapper.findAll('iframe')
    expect(frames).toHaveLength(1)
    expect(frames[0].attributes('src')).toContain('youtube-nocookie.com')
  })

  it('is drawn by the page\'s own renderer when it has one', async () => {
    const renderer = vi.fn().mockResolvedValue('<p>Ours</p>')
    const wrapper = mount(MarkdownEditor, { props: { modelValue: 'Hi', renderer }, global: { stubs: { teleport: true } } })
    await openPreview(wrapper)
    expect(renderer).toHaveBeenCalledWith('Hi', expect.any(AbortSignal))
    expect(previewArticle).not.toHaveBeenCalled()
    expect(wrapper.get('.article-body').text()).toBe('Ours')
  })

  it('asks for nothing when there is nothing to show', async () => {
    const wrapper = mountEditor('  ')
    await openPreview(wrapper)
    expect(previewArticle).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Nothing to preview yet.')
  })

  it('offers another try when it fails', async () => {
    previewArticle.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce('<p>Back</p>')
    const wrapper = mountEditor('Hi')
    await openPreview(wrapper)
    expect(wrapper.get('[role="alert"]').text()).toContain("Couldn't load the preview")
    await wrapper.get('.article-preview__retry').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Back')
  })

  it('keeps the latest article when an older answer arrives late', async () => {
    const answers: Array<(html: string) => void> = []
    previewArticle.mockImplementation(() => new Promise((resolve) => answers.push(resolve)))
    const wrapper = mountEditor('One')
    await openPreview(wrapper)
    await wrapper.setProps({ modelValue: 'Two' })
    answers[1]('<p>Two</p>')
    answers[0]('<p>One</p>')
    await flushPromises()
    expect(wrapper.get('.article-body').text()).toBe('Two')
  })
})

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
