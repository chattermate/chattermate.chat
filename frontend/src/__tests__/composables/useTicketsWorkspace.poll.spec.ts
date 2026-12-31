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
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { LIST_REFRESH_MS, useTicketsWorkspace } from '@/composables/useTicketsWorkspace'
import { ticketService } from '@/services/tickets'
import { apiErrorWithStatus } from '@/utils/apiError'

vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))
vi.mock('@/composables/useTicketSocket', () => ({ useTicketSocket: vi.fn() }))
vi.mock('@/services/tickets', () => ({ ticketService: { listTickets: vi.fn(), getStats: vi.fn() } }))

const list = { tickets: [{ id: 't1' }], pagination: { page: 1, total: 1 } }
const stats = { open: 1 }
// As the ticket service throws it: its sentence, and the status kept beside it
const failure = (status?: number, detail = 'Ticketing is not available on your plan') =>
  apiErrorWithStatus(status ? { response: { status, data: { detail } } } : new Error('Network Error'), 'Failed to load tickets')

const mounted: Array<{ unmount: () => void }> = []
const openPage = async () => {
  let api!: ReturnType<typeof useTicketsWorkspace>
  mounted.push(mount(defineComponent({ setup() { api = useTicketsWorkspace(); return () => null } })))
  await flushPromises()
  return api
}
const listCalls = () => vi.mocked(ticketService.listTickets).mock.calls.length
const waitPolls = (n: number) => vi.advanceTimersByTimeAsync(LIST_REFRESH_MS * n)

describe('tickets page polling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.mocked(ticketService.listTickets).mockReset().mockResolvedValue(list as any)
    vi.mocked(ticketService.getStats).mockReset().mockResolvedValue(stats as any)
  })
  afterEach(() => {
    mounted.splice(0).forEach((page) => page.unmount())
    vi.useRealTimers()
  })

  it('keeps the list fresh while the page is open', async () => {
    await openPage()
    await waitPolls(3)
    expect(listCalls()).toBe(4)
  })

  it('stops asking once the plan refuses, and shows why', async () => {
    vi.mocked(ticketService.listTickets).mockRejectedValue(failure(403))
    vi.mocked(ticketService.getStats).mockRejectedValue(failure(403))
    const page = await openPage()
    await waitPolls(10)
    expect(listCalls()).toBe(1)
    expect(page.planGated.value).toBe(true)
    expect(page.error.value).toContain('plan')
  })

  it('stops when the plan ends while the page is open', async () => {
    const page = await openPage()
    vi.mocked(ticketService.listTickets).mockRejectedValue(failure(403))
    await waitPolls(1)
    expect(listCalls()).toBe(2)
    // A background refresh that is refused still shows the gate, not a stale list
    expect(page.planGated.value).toBe(true)
    await waitPolls(10)
    expect(listCalls()).toBe(2)
  })

  it.each([
    ['a server error', failure(500, 'Internal Server Error')],
    ['a network error', failure()],
  ])('keeps polling through %s', async (_label, error) => {
    const page = await openPage()
    vi.mocked(ticketService.listTickets).mockRejectedValueOnce(error).mockRejectedValueOnce(error)
    await waitPolls(4)
    expect(listCalls()).toBe(5)
    // A passing failure in the background keeps the list on screen
    expect(page.error.value).toBeNull()
    expect(page.tickets.value).toHaveLength(1)
  })

  it('polls again once the server answers after a refusal', async () => {
    vi.mocked(ticketService.listTickets).mockRejectedValueOnce(failure(403))
    const page = await openPage()
    await waitPolls(3)
    expect(listCalls()).toBe(1)

    // The plan changed and the person asks again (a filter, a socket event)
    await page.refresh()
    expect(page.planGated.value).toBe(false)
    await waitPolls(2)
    expect(listCalls()).toBe(4)
  })

  it('starts no poll for an answer that comes after the page closed', async () => {
    let answer!: (value: unknown) => void
    vi.mocked(ticketService.listTickets).mockReturnValueOnce(new Promise((resolve) => { answer = resolve }) as any)
    mount(defineComponent({ setup() { useTicketsWorkspace(); return () => null } })).unmount()
    answer(list)
    await waitPolls(5)
    expect(listCalls()).toBe(1)
  })

  it('asks nothing after the page closes', async () => {
    await openPage()
    mounted.splice(0).forEach((page) => page.unmount())
    await waitPolls(5)
    expect(listCalls()).toBe(1)
  })
})
