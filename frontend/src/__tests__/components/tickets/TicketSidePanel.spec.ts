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

import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/composables/useUsers', () => ({
  useUsers: () => ({ users: { value: [] }, fetchUsers: vi.fn().mockResolvedValue([]) }),
}))

import TicketSidePanel from '../../../components/tickets/TicketSidePanel.vue'
import type { Ticket } from '../../../types/ticket'

const baseTicket = {
  id: 't1',
  ticket_number: 12,
  display_number: 'TKT-12',
  organization_id: 'org1',
  title: 'Refund never arrived',
  status: 'closed',
  priority: 'medium',
  source: 'chat_ai',
  reopened_count: 0,
} as Ticket

const createWrapper = (ticket: Partial<Ticket> = {}, linkedSessionIds: string[] = ['s1']) =>
  mount(TicketSidePanel, {
    props: {
      ticket: { ...baseTicket, ...ticket } as Ticket,
      linkedSessionIds,
      canManage: false,
    },
    global: { stubs: { 'font-awesome-icon': true } },
  })

const csatCard = (wrapper: ReturnType<typeof createWrapper>) =>
  wrapper.findAll('.panel-card').find((card) => card.text().startsWith('CSAT'))!

describe('TicketSidePanel CSAT card', () => {
  it('shows the score once the customer has rated', () => {
    const card = csatCard(
      createWrapper({
        csat_requested_at: '2026-07-20T10:00:00Z',
        csat_responded_at: '2026-07-20T11:00:00Z',
        csat_score: 4,
      }),
    )
    expect(card.text()).toContain('4/5')
    expect(card.findAll('.csat-stars font-awesome-icon-stub')).toHaveLength(5)
    expect(card.text()).toContain('Rated by the customer')
  })

  it('shows pending while the ask is out', () => {
    const card = csatCard(createWrapper({ csat_requested_at: '2026-07-20T10:00:00Z' }))
    expect(card.text()).toContain('Pending')
    expect(card.find('.csat-stars').exists()).toBe(false)
  })

  it('goes back to pending when a reopened ticket is asked again', () => {
    const card = csatCard(
      createWrapper({
        csat_score: 2,
        csat_responded_at: '2026-07-20T11:00:00Z',
        csat_requested_at: '2026-07-21T09:00:00Z',
      }),
    )
    expect(card.text()).toContain('Pending')
    expect(card.text()).not.toContain('2/5')
  })

  it('shows not requested before close', () => {
    const card = csatCard(createWrapper())
    expect(card.text()).toContain('Not requested')
    expect(card.text()).toContain('when the ticket is closed')
  })

  it('explains why a ticket with no conversation is never asked', () => {
    const card = csatCard(createWrapper({}, []))
    expect(card.text()).toContain('No linked conversation to rate')
  })
})

describe('TicketSidePanel linked conversation', () => {
  it('opens the chat the customer raised the ticket in last', async () => {
    const wrapper = createWrapper({}, ['first', 'latest'])
    await wrapper.find('.open-conversation').trigger('click')
    expect(push).toHaveBeenCalledWith({ path: '/conversations', query: { session: 'latest' } })
  })
})

describe('TicketSidePanel email given in chat', () => {
  const customer = { id: 'c1', full_name: 'Visitor Name', email: null }
  const mountWith = (props: { canManage?: boolean; unconfirmedEmail?: string | null }) =>
    mount(TicketSidePanel, {
      props: { ticket: { ...baseTicket, customer } as Ticket, linkedSessionIds: [], canManage: true, ...props },
      global: { stubs: { 'font-awesome-icon': true } },
    })

  it('says the email is not confirmed, and links it only once saved', async () => {
    const wrapper = mountWith({ unconfirmedEmail: 'mary@acme.com' })
    const note = wrapper.find('.unconfirmed-email')
    expect(note.text()).toContain('not confirmed')
    expect(note.text()).toContain('mary@acme.com')

    await note.find('button').trigger('click')
    expect(wrapper.emitted('set-customer')).toBeUndefined()
    await wrapper.find('.customer-save').trigger('click')

    // Without the visitor's name, which would rename the customer being linked
    expect(wrapper.emitted('set-customer')).toEqual([['mary@acme.com', '']])
  })

  it('only shows the email to someone who may not change the ticket', () => {
    const note = mountWith({ canManage: false, unconfirmedEmail: 'mary@acme.com' }).find('.unconfirmed-email')
    expect(note.text()).toContain('mary@acme.com')
    expect(note.find('button').exists()).toBe(false)
  })

  it('shows nothing when no such email was given', () => {
    expect(mountWith({ unconfirmedEmail: null }).find('.unconfirmed-email').exists()).toBe(false)
  })
})
