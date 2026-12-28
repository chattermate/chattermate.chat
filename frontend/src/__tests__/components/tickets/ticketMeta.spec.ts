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

import { describe, expect, it } from 'vitest'
import { unconfirmedEmail } from '../../../components/tickets/ticketMeta'
import type { Ticket, TicketActivity, TicketActivityType } from '../../../types/ticket'

const ticketOf = (email: string | null) => ({ customer: { id: 'c1', email } }) as Ticket
const activity = (activity_type: TicketActivityType, email?: string) =>
  ({ activity_type, activity_metadata: email ? { email } : null }) as TicketActivity
const given = (email: string) => activity('customer_email_given', email)

describe('unconfirmedEmail', () => {
  it('is the email last given in the chat', () => {
    expect(unconfirmedEmail(ticketOf(null), [given('a@acme.com'), given('b@acme.com'), activity('comment')])).toBe('b@acme.com')
  })

  it('is there for a ticket with no customer', () => {
    expect(unconfirmedEmail({ customer: null } as Ticket, [given('a@acme.com')])).toBe('a@acme.com')
  })

  it('is none when nobody gave one, or it is the customer\'s own', () => {
    expect(unconfirmedEmail(ticketOf(null), [activity('comment')])).toBeNull()
    expect(unconfirmedEmail(ticketOf('A@acme.com'), [given('a@acme.com')])).toBeNull()
  })

  it('is settled once the team links a customer, until another is given', () => {
    const settled = [given('a@acme.com'), activity('customer_linked')]
    expect(unconfirmedEmail(ticketOf('team-pick@acme.com'), settled)).toBeNull()
    expect(unconfirmedEmail(ticketOf('team-pick@acme.com'), [...settled, given('b@acme.com')])).toBe('b@acme.com')
  })
})
