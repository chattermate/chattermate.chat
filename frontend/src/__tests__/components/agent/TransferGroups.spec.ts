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

import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('@/services/agent', () => ({ agentService: { getHandoverFallback: vi.fn().mockResolvedValue([]) } }))

import TransferGroups from '@/components/agent/TransferGroups.vue'
import type { User, UserGroup } from '@/types/user'

const user = (full_name: string, is_active = true) => ({ id: full_name, full_name, email: `${full_name}@example.com`, is_active }) as User
const group = (id: string, users?: User[]) => ({ id, name: `Team ${id}`, organization_id: 'o', users }) as UserGroup

const render = (groups: UserGroup[], props = {}) => mount(TransferGroups, {
  props: { groups, loading: false, disabled: false, modelValue: [], ...props },
  global: { stubs: { RouterLink: { template: '<a><slot /></a>' }, FontAwesomeIcon: true } },
})

describe('TransferGroups', () => {
  it('says how many people each group has, counting only the active ones', () => {
    const wrapper = render([
      group('a', [user('Ana Lee')]), group('b', [user('Ana Lee'), user('Ben'), user('Cy', false)]),
      group('c', [user('Cy', false)]), group('d'),
    ])
    expect(wrapper.findAll('.group-card__text').map((card) => card.text())).toEqual([
      'Team a1 person', 'Team b2 people', 'Team cNobody active', 'Team d'])
    expect(wrapper.find('.initials').text()).toBe('AL')
  })

  it('chooses a group', async () => {
    const wrapper = render([group('a', [user('Ana')]), group('b', [])], { modelValue: ['b'] })
    await wrapper.findAll('input')[0].setValue(true)
    expect(wrapper.emitted('update:modelValue')).toEqual([[['b', 'a']]])
  })

  it('can only be read while the page is not being edited', () => {
    expect(render([group('a')], { disabled: true }).find('input').element.disabled).toBe(true)
  })

  it('offers to create a group when there is none, and waits while they load', () => {
    expect(render([]).text()).toContain('Create a group')
    expect(render([], { loading: true }).text()).not.toContain('Create a group')
  })
})
