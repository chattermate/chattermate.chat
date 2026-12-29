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

const push = vi.hoisted(() => vi.fn())
const inSession = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/composables/useTicketSocket', () => ({ useTicketSocket: vi.fn() }))
vi.mock('@/services/tickets', () => ({ ticketService: { getTicketsInSession: inSession } }))

import LinkedTicketCard from '@/components/tickets/LinkedTicketCard.vue'

const ticket = (n: number) => ({ id: `t${n}`, display_number: `TKT-${n}`, title: `Problem ${n}`, status: 'open' })
const card = async (sessionId = 's1') => {
  const wrapper = mount(LinkedTicketCard, { props: { sessionId } })
  await flushPromises()
  return wrapper
}

describe('the tickets of a chat', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lists each one, and opens the one clicked', async () => {
    inSession.mockResolvedValue([ticket(2), ticket(1)])
    const wrapper = await card()
    expect(wrapper.text()).toContain('Linked tickets')
    expect(wrapper.findAll('.ticket-number').map((n) => n.text())).toEqual(['TKT-2', 'TKT-1'])
    await wrapper.findAll('.view-btn')[1].trigger('click')
    expect(push).toHaveBeenCalledWith('/tickets/t1')
  })

  it('shows nothing for a chat without one', async () => {
    inSession.mockResolvedValue([])
    expect((await card()).find('.linked-ticket-card').exists()).toBe(false)
  })

  it('drops an answer for a chat left meanwhile', async () => {
    let late: (value: unknown) => void = () => undefined
    inSession.mockReturnValueOnce(new Promise((resolve) => { late = resolve }))
    const wrapper = await card('s1')
    inSession.mockResolvedValue([ticket(3)])
    await wrapper.setProps({ sessionId: 's2' })
    await flushPromises()
    late([ticket(1)])
    await flushPromises()
    expect(wrapper.text()).toContain('TKT-3')
    expect(wrapper.text()).not.toContain('TKT-1')
  })
})
