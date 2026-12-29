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

const { getHandoverFallback } = vi.hoisted(() => ({ getHandoverFallback: vi.fn() }))
vi.mock('@/services/agent', () => ({ agentService: { getHandoverFallback } }))

import HandoverFallbackNote from '@/components/agent/HandoverFallbackNote.vue'
import type { User } from '@/types/user'

const member = (is_active: boolean) => ({ id: 'u1', is_active }) as User
const text = async (selectedIds: string[], users?: User[]) => {
  const wrapper = mount(HandoverFallbackNote, { props: { groups: [{ id: 'g1', users }], selectedIds } })
  await flushPromises()
  return wrapper.find('[role="status"]').exists() ? wrapper.findAll('p').map((p) => p.text()) : null
}

describe('HandoverFallbackNote', () => {
  beforeEach(() => { getHandoverFallback.mockReset().mockResolvedValue(['Ana', 'Ben']) })

  it('names who gets the chats when no group is chosen', async () => {
    expect(await text([])).toEqual([
      'Chats go to everyone who can answer them', 'No group chosen, so Ana and Ben get them.'])
  })

  it('reads right for a team of one', async () => {
    getHandoverFallback.mockResolvedValue(['Ana'])
    expect((await text([]))?.[1]).toBe('No group chosen, so Ana gets them.')
  })

  it('counts the people past the first three', async () => {
    getHandoverFallback.mockResolvedValue(['A', 'B', 'C', 'D', 'E'])
    expect((await text([]))?.[1]).toBe('No group chosen, so A, B, C and 2 more get them.')
  })

  it.each([[[]], [[member(false)]]])('says so when nobody active is in the chosen group', async (users) => {
    expect((await text(['g1'], users))?.[1]).toBe('Nobody is active in the groups you chose, so Ana and Ben get them.')
  })

  it('stays out of the way when a chosen group has someone, or its members are unknown', async () => {
    expect(await text(['g1'], [member(true)])).toBeNull()
    expect(await text(['g1'])).toBeNull()
    expect(await text(['another'])).toBeNull()
  })

  it('still says where chats go when the names do not load', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getHandoverFallback.mockRejectedValue(new Error('offline'))
    expect(await text([])).toEqual(['Chats go to everyone who can answer them', 'No group chosen.'])
  })
})
