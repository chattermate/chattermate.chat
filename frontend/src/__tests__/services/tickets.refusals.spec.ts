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

vi.mock('@/services/api', () => ({ default: { get: vi.fn() } }))

import api from '@/services/api'
import { ticketService } from '@/services/tickets'
import { isPermanentRefusal } from '@/utils/apiRefusal'

const answer = (status: number) => ({ response: { status, data: { detail: 'Ticketing is not available on your plan' } } })

describe('ticketService refusals', () => {
  it('keeps the status of a refused list, beside its sentence', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(answer(403))
    const error = await ticketService.listTickets().catch((e) => e)
    expect(error.message).toBe('Ticketing is not available on your plan')
    expect(isPermanentRefusal(error)).toBe(true)
  })

  it('throws when a chat\'s tickets are refused, so the card can stop asking', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(answer(403))
    const error = await ticketService.getTicketsInSession('s1').catch((e) => e)
    expect(isPermanentRefusal(error)).toBe(true)
  })

  it('shows no tickets for a chat on a passing failure', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(answer(500))
    await expect(ticketService.getTicketsInSession('s1')).resolves.toEqual([])
    vi.mocked(api.get).mockRejectedValueOnce(new Error('Network Error'))
    await expect(ticketService.getTicketsInSession('s1')).resolves.toEqual([])
  })
})
