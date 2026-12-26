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

import { onBeforeUnmount, onMounted } from 'vue'
import type { AxiosError } from 'axios'
import { chatService } from '@/services/chat'
import type { InboxCounts } from '@/types/chat'
import { ticketService } from '@/services/tickets'
import { canAccessPath } from '@/router/routePermissions'
import { isEmbeddedShopify } from '@/utils/shopifyEmbed'
import emitter from '@/utils/emitter'
import { createSharedResource } from '@/utils/sharedResource'

/** How often the badges refresh while the tab is visible. */
export const NAV_COUNTS_POLL_MS = 60_000

/** Responses that mean "this will never work for you": stop asking. */
const PERMANENT_REFUSALS = new Set([403, 404])

const isPermanentRefusal = (error: unknown) =>
  PERMANENT_REFUSALS.has((error as AxiosError)?.response?.status ?? 0)

/**
 * One badge's number, shared by every page. A refusal shows no badge and is
 * remembered, so the timer leaves it alone; the next page may ask again, in
 * case the plan or the role has changed.
 */
function createNavCount(ask: () => Promise<number>) {
  let refused = false
  const count = createSharedResource<number | null>(async () => {
    try {
      const value = await ask()
      refused = false
      return value
    } catch (error) {
      refused = isPermanentRefusal(error)
      if (refused) return null
      throw error
    }
  })
  return { ...count, isRefused: () => refused }
}

const waitingForHuman = createNavCount(async () => (await chatService.getInboxCounts()).waiting_for_human)
const openTickets = createNavCount(async () => (await ticketService.getCounts()).open)

type NavCount = typeof waitingForHuman

// A passing failure keeps the last count until the next poll
const settle = (requests: Promise<void>[]) => Promise.allSettled(requests)

/**
 * Counts for the navigation badges: conversations waiting for a human (Inbox)
 * and open tickets (Tickets).
 *
 * Fetched when a page opens without a recent count, every NAV_COUNTS_POLL_MS
 * while the tab is visible, as soon as a hidden tab comes back, and right after
 * this agent takes, hands over, reassigns or closes a chat ('inbox-changed').
 * Org-wide handovers reach no socket room this user is in, so polling is what
 * keeps "waiting" honest.
 *
 * A count the user may not see stays null (no badge), and a refusal stops the
 * polling, so an org without ticketing is not asked every minute.
 */
export function useNavCounts() {
  const allowed: NavCount[] = []
  if (!isEmbeddedShopify()) {
    if (canAccessPath('/conversations')) allowed.push(waitingForHuman)
    if (canAccessPath('/tickets')) allowed.push(openTickets)
  }
  let timer: ReturnType<typeof setInterval> | null = null

  const working = () => allowed.filter((count) => !count.isRefused())
  const refresh = () => settle(working().map((count) => count.refresh()))
  // The inbox (or another page) may have just asked: a poll that soon would only repeat it
  const poll = () => settle(working().map((count) => count.refreshIfStale()))

  const onInboxCounts = (counts: InboxCounts) => waitingForHuman.set(counts.waiting_for_human)

  const stopPolling = () => {
    if (timer) clearInterval(timer)
    timer = null
  }

  const startPolling = () => {
    stopPolling()
    if (allowed.length) timer = setInterval(poll, NAV_COUNTS_POLL_MS)
  }

  const onVisibilityChange = () => {
    if (document.hidden) {
      stopPolling()
    } else {
      void refresh()
      startPolling()
    }
  }

  onMounted(() => {
    void settle(allowed.map((count) => count.refreshIfStale()))
    startPolling()
    document.addEventListener('visibilitychange', onVisibilityChange)
    emitter.on('inbox-changed', refresh)
    emitter.on('inbox-counts', onInboxCounts)
  })

  onBeforeUnmount(() => {
    stopPolling()
    document.removeEventListener('visibilitychange', onVisibilityChange)
    emitter.off('inbox-changed', refresh)
    emitter.off('inbox-counts', onInboxCounts)
  })

  return { waitingForHuman: waitingForHuman.data, openTickets: openTickets.data, refresh }
}
