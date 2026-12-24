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

const service = vi.hoisted(() => ({ list: vi.fn(), teach: vi.fn(), change: vi.fn(), remove: vi.fn() }))
const perms = vi.hoisted(() => ({ canTeach: true }))
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('@/services/taughtAnswers', async (original) => ({ ...(await original<object>()), taughtAnswersService: service }))
vi.mock('@/utils/permissions', () => ({ permissionChecks: { canTeachAgents: () => perms.canTeach } }))
vi.mock('vue-sonner', () => ({ toast }))

import TrainTab from '@/components/agent/train/TrainTab.vue'
import TeachAnswerDialog from '@/components/agent/train/TeachAnswerDialog.vue'
import ActionMenu from '@/components/common/ActionMenu.vue'
import ToggleSwitch from '@/components/common/ToggleSwitch.vue'

const LIMITS = { question_chars: 20, answer_chars: 30, answers: 3, total_chars: 100 }
const taught = (id: string, more: object = {}) => ({
  id, question: `Question ${id}`, answer: `Answer ${id}`, enabled: true, version: 1,
  updated_at: new Date().toISOString(), updated_by_name: 'Maya', ...more,
})
const refused = (status: number, detail: object) => ({ response: { status, data: { detail } } })
const global = { stubs: { 'font-awesome-icon': true } }

beforeEach(() => {
  vi.resetAllMocks()
  perms.canTeach = true
})

describe('TrainTab', () => {
  const mountTab = async (items: object[]) => {
    service.list.mockResolvedValue({ items, limits: LIMITS })
    const wrapper = mount(TrainTab, { props: { agentId: 'agent-1' }, global })
    await flushPromises()
    return wrapper
  }

  it('invites a first answer, or a test of the AI', async () => {
    const wrapper = await mountTab([])
    expect(wrapper.text()).toContain('Teach your AI its first answer')
    await wrapper.findAll('button').find((b) => b.text() === 'Test your AI')!.trigger('click')
    expect(wrapper.emitted('test')).toHaveLength(1)
  })

  it('lists each answer with who taught it, and says when one is off', async () => {
    const wrapper = await mountTab([taught('a'), taught('b', { enabled: false })])
    const [first, second] = wrapper.findAll('.item')
    expect(first.text()).toContain('Maya · ')
    expect(second.text()).toContain('Off · Not used in answers')
  })

  it('offers to load again after a failure', async () => {
    service.list.mockRejectedValueOnce(new Error('offline'))
    const wrapper = mount(TrainTab, { props: { agentId: 'agent-1' }, global })
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('We could not load your answers.')

    service.list.mockResolvedValue({ items: [taught('a')], limits: LIMITS })
    await wrapper.find('.link').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.item')).toHaveLength(1)
  })

  it('switches an answer off', async () => {
    const wrapper = await mountTab([taught('a')])
    service.change.mockResolvedValue(taught('a', { enabled: false, version: 2 }))
    wrapper.findComponent(ToggleSwitch).vm.$emit('update:model-value', false)
    await flushPromises()
    expect(service.change).toHaveBeenCalledWith('agent-1', expect.objectContaining({ id: 'a', version: 1 }), { enabled: false })
    expect(wrapper.text()).toContain('Not used in answers')
  })

  it("shows a teammate's change instead of switching over it", async () => {
    const wrapper = await mountTab([taught('a')])
    service.change.mockRejectedValue(refused(409, {
      code: 'changed', message: 'Someone changed this answer.', current: taught('a', { answer: 'Theirs', version: 2 }),
    }))
    wrapper.findComponent(ToggleSwitch).vm.$emit('update:model-value', false)
    await flushPromises()
    expect(toast.error).toHaveBeenCalledWith('Someone changed this answer.')
    expect(wrapper.text()).toContain('Theirs')
  })

  it('deletes after asking, also when a teammate already did', async () => {
    const wrapper = await mountTab([taught('a'), taught('b')])
    service.remove.mockRejectedValue(refused(404, { code: 'deleted', message: 'Someone deleted this answer.' }))
    wrapper.findComponent(ActionMenu).vm.$emit('select', 'delete')
    await flushPromises()
    expect(service.remove).not.toHaveBeenCalled()
    await wrapper.find('.btn.danger').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.item').map((i) => i.find('.question').text())).toEqual(['Question b'])
  })

  it('stops at the limit and says why', async () => {
    const wrapper = await mountTab([taught('a'), taught('b'), taught('c')])
    expect(wrapper.find('.tab-head .btn').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('You have all 3 answers.')
  })

  it('finds an answer once there are many', async () => {
    const wrapper = await mountTab(['a', 'b', 'c', 'd', 'e', 'f'].map((id) => taught(id)))
    await wrapper.find('input[type="search"]').setValue('ANSWER F')
    expect(wrapper.findAll('.item')).toHaveLength(1)

    // Fewer than it takes to show the box: still there while it filters
    service.remove.mockResolvedValue(undefined)
    wrapper.findComponent(ActionMenu).vm.$emit('select', 'delete')
    await flushPromises()
    await wrapper.find('.btn.danger').trigger('click')
    await flushPromises()
    await wrapper.find('input[type="search"]').setValue('zzz')
    expect(wrapper.text()).toContain('No answers match “zzz”')
  })

  it('is read-only for someone who may not teach', async () => {
    perms.canTeach = false
    const wrapper = await mountTab([taught('a')])
    expect(wrapper.findAll('button')).toHaveLength(0)
    expect(wrapper.text()).toContain('Ask an admin to change these answers.')
  })
})

describe('TeachAnswerDialog', () => {
  const mountDialog = (props: object = {}) =>
    mount(TeachAnswerDialog, { props: { agentId: 'agent-1', limits: LIMITS, ...props }, global })
  const button = (wrapper: ReturnType<typeof mountDialog>, text: string) =>
    wrapper.findAll('button').find((b) => b.text() === text)!
  const write = async (wrapper: ReturnType<typeof mountDialog>, question: string, answer: string) => {
    const [q, a] = wrapper.findAll('textarea')
    await q.setValue(question)
    await a.setValue(answer)
  }

  it('starts from the reply being improved, and says the customer sees nothing', async () => {
    const wrapper = mountDialog({ draft: { question: 'Price?', said: 'No idea.' } })
    expect((wrapper.findAll('textarea')[0].element as HTMLTextAreaElement).value).toBe('Price?')
    expect(wrapper.text()).toContain('This is not sent to the customer.')
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()

    await button(wrapper, "Use the AI's answer as a start").trigger('click')
    expect((wrapper.findAll('textarea')[1].element as HTMLTextAreaElement).value).toBe('No idea.')
  })

  it('saves trimmed text', async () => {
    const wrapper = mountDialog()
    service.teach.mockResolvedValue(taught('a'))
    await write(wrapper, ' Price? ', ' $20 ')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(service.teach).toHaveBeenCalledWith('agent-1', 'Price?', '$20')
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('lets someone paste too much, and says how much to cut', async () => {
    const wrapper = mountDialog()
    await write(wrapper, '😀'.repeat(20), 'y')
    expect(wrapper.text()).not.toContain('Too long')
    await write(wrapper, 'x'.repeat(21), 'y')
    expect(wrapper.text()).toContain('Too long. Remove 1 character.')
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
  })

  it('asks the server for the limits when it was not given them', async () => {
    service.list.mockResolvedValue({ items: [], limits: LIMITS })
    const wrapper = mountDialog({ limits: null })
    await write(wrapper, 'q', 'y'.repeat(32))
    await flushPromises()
    expect(wrapper.text()).toContain('Too long. Remove 2 characters.')
  })

  it('keeps the text when saving fails', async () => {
    const wrapper = mountDialog()
    service.teach.mockRejectedValue(new Error('offline'))
    await write(wrapper, 'Price?', '$20')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('Your text is still here')
    expect((wrapper.findAll('textarea')[1].element as HTMLTextAreaElement).value).toBe('$20')
  })

  it('replaces the answer already taught, and switches it on', async () => {
    const wrapper = mountDialog()
    const known = taught('a', { answer: 'Old price', enabled: false, version: 4 })
    service.teach.mockRejectedValue(refused(409, { code: 'already_taught', message: 'You already taught an answer for this.', current: known }))
    service.change.mockResolvedValue(taught('a'))
    await write(wrapper, 'Price?', '$20')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('Old price')

    await button(wrapper, 'Replace it with mine').trigger('click')
    await flushPromises()
    expect(service.change).toHaveBeenCalledWith('agent-1', known, { question: 'Price?', answer: '$20', enabled: true })
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('still switches it on when replacing it takes a second try', async () => {
    const wrapper = mountDialog()
    const known = taught('a', { enabled: false })
    service.teach.mockRejectedValue(refused(409, { code: 'already_taught', message: 'Already.', current: known }))
    service.change.mockRejectedValueOnce(refused(409, { code: 'no_room', message: 'Your answers are too long together.' }))
    service.change.mockResolvedValueOnce(taught('a'))
    await write(wrapper, 'Price?', '$20')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    await button(wrapper, 'Replace it with mine').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('too long together')

    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(service.change).toHaveBeenLastCalledWith('agent-1', known, expect.objectContaining({ enabled: true }))
  })

  it('keeps focus in the dialog when it refuses, or asks before leaving', async () => {
    const wrapper = mount(TeachAnswerDialog, { props: { agentId: 'agent-1', limits: LIMITS }, global, attachTo: document.body })
    service.teach.mockRejectedValue(new Error('offline'))
    await write(wrapper, 'Price?', '$20')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.find('.refusal').element)
    await button(wrapper, 'Cancel').trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(button(wrapper, 'Keep editing').element)
    wrapper.unmount()
  })

  it('does not replace another answer while editing one', async () => {
    const wrapper = mountDialog({ taught: taught('a') })
    service.change.mockRejectedValue(refused(409, { code: 'already_taught', message: 'Already.', current: taught('b') }))
    await write(wrapper, 'Question b', 'x')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(button(wrapper, 'Replace it with mine')).toBeUndefined()
  })

  it('teaches the text again when the answer was deleted meanwhile', async () => {
    const wrapper = mountDialog({ taught: taught('a') })
    service.change.mockRejectedValue(refused(404, { code: 'deleted', message: 'Someone deleted this answer.' }))
    service.teach.mockResolvedValue(taught('z'))
    await write(wrapper, 'Price?', '$20')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    await button(wrapper, 'Save as new').trigger('click')
    await flushPromises()
    expect(service.teach).toHaveBeenCalledWith('agent-1', 'Price?', '$20')
  })

  it('asks before losing what was written, and closes right away when nothing was', async () => {
    const untouched = mountDialog()
    await button(untouched, 'Cancel').trigger('click')
    expect(untouched.emitted('close')).toHaveLength(1)

    const wrapper = mountDialog()
    await write(wrapper, 'Price?', '$20')
    await button(wrapper, 'Cancel').trigger('click')
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(wrapper.text()).toContain('Leave without saving?')
    await button(wrapper, 'Leave').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })
})
