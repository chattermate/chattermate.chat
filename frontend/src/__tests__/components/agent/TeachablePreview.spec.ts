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

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import { toast } from 'vue-sonner'
import TeachablePreview from '@/components/agent/train/TeachablePreview.vue'
import TeachAnswerDialog from '@/components/agent/train/TeachAnswerDialog.vue'
import { permissionChecks } from '@/utils/permissions'

vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/utils/permissions', () => ({ permissionChecks: { canTeachAgents: vi.fn() } }))

const POSTED = { type: 'IMPROVE_ANSWER', question: 'Where is my order?', said: 'No idea.' }
let wrapper: VueWrapper

const mountPreview = (canTeach = true) => {
  vi.mocked(permissionChecks.canTeachAgents).mockReturnValue(canTeach)
  wrapper = mount(TeachablePreview, {
    props: { agentId: 'a1', frameUrl: 'http://api.test/widgets/w1/frame' },
    global: { stubs: { TeachAnswerDialog: true } },
    attachTo: document.body,
  })
}
const frameWindow = () => (wrapper.get('iframe').element as HTMLIFrameElement).contentWindow
const post = async (data: unknown, source: Window | null = frameWindow()) => {
  window.dispatchEvent(new MessageEvent('message', { data, source }))
  await wrapper.vm.$nextTick()
}
const dialog = () => wrapper.findComponent(TeachAnswerDialog)

beforeEach(() => vi.clearAllMocks())
afterEach(() => wrapper.unmount())

describe('TeachablePreview', () => {
  it('opens the dialog with the exchange its widget posts, and says how to check a saved answer', async () => {
    mountPreview()
    expect(wrapper.get('iframe').attributes('src')).toBe('http://api.test/widgets/w1/frame?teach=1')
    await post(POSTED)
    expect(dialog().props()).toMatchObject({ agentId: 'a1', draft: { question: POSTED.question, said: POSTED.said } })

    dialog().vm.$emit('saved', {})
    await wrapper.vm.$nextTick()
    expect(dialog().exists()).toBe(false)
    expect(toast.success).toHaveBeenCalledWith('Saved. Ask again to see the new answer.')
  })

  it('keeps an answer being written when another reply is picked', async () => {
    mountPreview()
    await post(POSTED)
    await post({ ...POSTED, question: 'Another?' })
    expect(dialog().props('draft')).toMatchObject({ question: POSTED.question })
  })

  it('ignores other windows and other messages', async () => {
    mountPreview()
    await post(POSTED, window)
    await post({ type: 'WIDGET_READY' })
    expect(dialog().exists()).toBe(false)
  })

  it('offers nothing to someone who cannot teach the agent', async () => {
    mountPreview(false)
    expect(wrapper.get('iframe').attributes('src')).not.toContain('teach')
    await post(POSTED)
    expect(dialog().exists()).toBe(false)
  })
})
