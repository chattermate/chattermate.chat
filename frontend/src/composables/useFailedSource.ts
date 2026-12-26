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

import { computed, ref } from 'vue'
import { knowledgeService } from '@/services/knowledge'
import { userService } from '@/services/user'
import { newestFailedWebsite } from '@/composables/useCrawlCheck'
import { createSharedResource } from '@/utils/sharedResource'
import type { QueueItem } from '@/types/knowledge'

// Organizations seen to have indexed knowledge: nothing left to report for them until a reload
const learnedOrgs = new Set<string>()

const DISMISSED_KEY = 'chattermate:failed-source-dismissed:v2'
const DISMISSED_KEPT = 20

const readDismissed = (): number[] => {
  try {
    const parsed = JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? '[]')
    return Array.isArray(parsed) ? parsed.filter((id): id is number => typeof id === 'number') : []
  } catch {
    return []
  }
}

const failedSource = createSharedResource<QueueItem | null>(async () => {
  const orgId = userService.getCurrentUser()?.organization_id
  // An organization that has learned something does not go back to knowing nothing.
  if (!orgId || learnedOrgs.has(orgId)) return null
  try {
    const indexed = await knowledgeService.getKnowledgeByOrganization(orgId, 1, 1)
    if ((indexed?.pagination?.total ?? indexed?.knowledge?.length ?? 0) > 0) {
      learnedOrgs.add(orgId)
      return null
    }
    const queue = await knowledgeService.getOrgQueueItems(orgId)
    const items = (queue?.queue_items ?? []) as QueueItem[]
    const crawling = items.some((i) => i.status === 'pending' || i.status === 'processing')
    return crawling ? null : newestFailedWebsite(items)
  } catch (err) {
    // No permission to see knowledge, or the call failed: say nothing.
    console.error('Failed to check for an unreadable website:', err)
    return null
  }
})

/**
 * The website that failed to read, while the organization has learned nothing.
 *
 * A site that fails after the wizard's first look is only reported on the Test
 * step, so someone who has already moved on to the dashboard never hears of it
 * and runs an agent that answers from nothing. This keeps the reason in front
 * of them, with the way round it, until a source is indexed or they dismiss it.
 */
export function useFailedSource() {
  const failure = failedSource.data
  const dismissedIds = ref<number[]>(readDismissed())

  const visible = computed(() => (failure.value && !dismissedIds.value.includes(failure.value.id) ? failure.value : null))

  /**
   * On opening a page. A failure on screen is always checked again, since they
   * may have just replaced or removed that source; "nothing to report" is reused.
   */
  const refreshOnPageOpen = () => (visible.value ? failedSource.refresh() : failedSource.refreshIfStale())

  const dismiss = () => {
    if (!failure.value) return
    // Several can be dismissed: removing the newest failure brings an older one back as the newest.
    dismissedIds.value = [...dismissedIds.value, failure.value.id].slice(-DISMISSED_KEPT)
    try {
      localStorage.setItem(DISMISSED_KEY, JSON.stringify(dismissedIds.value))
    } catch {
      // Hidden for this visit; it may come back on the next one.
    }
  }

  return { failure: visible, refresh: failedSource.refresh, refreshOnPageOpen, dismiss }
}
