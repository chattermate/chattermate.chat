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
import { defineComponent, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { useTicketDetail } from '@/composables/useTicketDetail'
import { ticketService } from '@/services/tickets'
import type { TicketDetail } from '@/types/ticket'
import { apiErrorWithStatus } from '@/utils/apiError'

vi.mock('@/composables/useTicketSocket', () => ({ useTicketSocket: vi.fn() }))
vi.mock('@/services/tickets', () => ({
  ticketService: { getTicket: vi.fn(), getInvestigation: vi.fn().mockResolvedValue(null) },
}))

const IDLE_POLL_MS = 15_000
const detail = { ticket: { id: 't1' }, activities: [], runs: [] } as unknown as TicketDetail

const failure = (status: number) =>
  apiErrorWithStatus({ response: { status, data: { detail: 'Ticket not found' } } }, 'Failed to load the ticket')

const openTicket = (id = ref('t1')) =>
  ({ id, page: mount(defineComponent({ setup() { useTicketDetail(id); return () => null } })) })

describe('ticket page polling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.mocked(ticketService.getTicket).mockReset().mockResolvedValue(detail)
  })
  afterEach(() => vi.useRealTimers())

  it('keeps an open ticket fresh', async () => {
    const { page } = openTicket()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS)
    expect(ticketService.getTicket).toHaveBeenCalledTimes(2)
    page.unmount()
  })

  it('stops for good when the page closes while a refresh is on its way', async () => {
    let answer!: (value: TicketDetail) => void
    const { page } = openTicket()
    await flushPromises()
    vi.mocked(ticketService.getTicket).mockReturnValueOnce(new Promise((resolve) => { answer = resolve }))
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS)

    page.unmount()
    answer(detail)
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS * 4)

    expect(ticketService.getTicket).toHaveBeenCalledTimes(2)
  })

  it('asks for nothing once the address has moved on to another page', async () => {
    const { id, page } = openTicket()
    await flushPromises()
    id.value = ''
    await flushPromises()
    page.unmount()
    expect(ticketService.getTicket).toHaveBeenCalledTimes(1)
  })

  it.each([403, 404])('stops polling a ticket the server refuses (%i)', async (status) => {
    const { page } = openTicket()
    await flushPromises()
    vi.mocked(ticketService.getTicket).mockRejectedValue(failure(status))
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS * 5)
    expect(ticketService.getTicket).toHaveBeenCalledTimes(2)
    page.unmount()
  })

  it('keeps polling through a passing failure', async () => {
    const { page } = openTicket()
    await flushPromises()
    vi.mocked(ticketService.getTicket).mockRejectedValueOnce(failure(500)).mockRejectedValueOnce(new Error('Network Error'))
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS * 4)
    expect(ticketService.getTicket).toHaveBeenCalledTimes(5)
    page.unmount()
  })

  it('polls again when another ticket opens after a refusal', async () => {
    vi.mocked(ticketService.getTicket).mockRejectedValueOnce(failure(404))
    const { id, page } = openTicket()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS * 3)
    expect(ticketService.getTicket).toHaveBeenCalledTimes(1)

    id.value = 't2'
    await flushPromises()
    await vi.advanceTimersByTimeAsync(IDLE_POLL_MS * 2)
    expect(ticketService.getTicket).toHaveBeenCalledTimes(4)
    page.unmount()
  })
})
