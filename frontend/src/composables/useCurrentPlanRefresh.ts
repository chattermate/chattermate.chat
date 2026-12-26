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

import { onMounted } from 'vue'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import { createSharedResource } from '@/utils/sharedResource'

const { hasEnterpriseModule, subscriptionStore, initializeSubscriptionStore } = useEnterpriseFeatures()

// The store holds the plan itself; this only remembers when it was last asked for
const planRequest = createSharedResource(async () => {
  await initializeSubscriptionStore()
  await subscriptionStore.value.fetchCurrentPlan()
})

/** Keeps the plan the dashboard shows (sidebar plan card, promos) up to date as pages open. */
export function useCurrentPlanRefresh() {
  if (!hasEnterpriseModule) return
  onMounted(() =>
    planRequest.refreshIfStale().catch((err) => console.error('Error loading the current plan:', err)),
  )
}
