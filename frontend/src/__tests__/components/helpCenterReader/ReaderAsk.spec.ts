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

const askService = vi.fn()
vi.mock('@/services/helpCenterReader', () => ({
  helpCenterReaderService: { ask: (...args: unknown[]) => askService(...args) },
}))

import ReaderAsk from '@/components/helpCenterReader/ReaderAsk.vue'

beforeEach(() => askService.mockReset())

describe('ReaderAsk', () => {
  it('answers a question', async () => {
    let answer!: (text: string) => void
    askService.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const wrapper = mount(ReaderAsk)
    await wrapper.find('input').setValue('  How do I reset?  ')
    await wrapper.find('form').trigger('submit')
    expect(wrapper.find('button').text()).toBe('Asking…')
    answer('Use the reset link.\nIt lasts an hour.')
    await flushPromises()
    expect(askService).toHaveBeenCalledWith('How do I reset?')
    expect(wrapper.find('.ask__answer').text()).toContain('Use the reset link.')
    expect(wrapper.find('button').text()).toBe('Ask')
  })

  it('waits for a real question', async () => {
    const wrapper = mount(ReaderAsk)
    await wrapper.find('input').setValue('Hi')
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    await wrapper.find('form').trigger('submit')
    expect(askService).not.toHaveBeenCalled()
  })

  it('shows why it could not answer, and answers the next time', async () => {
    askService.mockRejectedValueOnce(new Error('Too many questions. Try again in a minute.'))
      .mockResolvedValueOnce('An answer.')
    const wrapper = mount(ReaderAsk)
    await wrapper.find('input').setValue('How do I reset?')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toBe('Too many questions. Try again in a minute.')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.find('.ask__answer').text()).toBe('An answer.')
  })

  it('sends one question at a time', async () => {
    let answer!: (text: string) => void
    askService.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const wrapper = mount(ReaderAsk)
    await wrapper.find('input').setValue('How do I reset?')
    await wrapper.find('form').trigger('submit')
    await wrapper.find('form').trigger('submit')
    expect(askService).toHaveBeenCalledTimes(1)
    answer('Done.')
    await flushPromises()
    wrapper.unmount()
  })
})
