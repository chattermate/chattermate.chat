import type { ApiClient } from './client'
import type { Schemas } from './types'

/** The tickets whose title has `search` in it. */
export async function findTickets(api: ApiClient, search: string): Promise<Schemas['TicketListItem'][]> {
  return (await api.get<Schemas['TicketListResponse']>('/tickets', { params: { search } })).tickets
}

/**
 * New tickets are queued for the AI investigator by default; the e2e stack runs no
 * worker, so setup turns that off and tickets stay exactly as the test made them.
 */
export async function disableAutoInvestigation(api: ApiClient): Promise<void> {
  await api.put('/tickets/settings', { data: { auto_investigate_on_create: false } })
}
