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

import { computed, shallowRef, type Ref } from 'vue'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'

/** What the store module gives for one agent */
interface ShopifyIntegration {
  shopifyConnected: Ref<boolean>
  shopifyShopDomain: Ref<string>
  shopifyIntegrationEnabled: Ref<boolean>
  checkShopifyStatus: () => Promise<void>
  fetchAgentShopifyConfig: () => Promise<void>
  toggleShopifyIntegration: () => Promise<void>
  saveShopifyConfig: () => Promise<void>
}

interface ShopifyIntegrationModule {
  useShopifyIntegration?: (agentId: string) => ShopifyIntegration
}

const { loadModule, moduleImports } = useEnterpriseFeatures()

// Requested with the page, so it is usually here before an agent opens; null
// when there is none or it failed to load
const loading = loadModule(moduleImports.shopifyIntegration) as Promise<ShopifyIntegrationModule | null>

/**
 * An agent's Shopify store. The module may still be loading when the agent
 * opens (a refresh on its page), so every call waits for it; without the
 * module the agent has no store.
 */
export function useAgentShopify(agentId: string) {
  const integration = shallowRef<ShopifyIntegration | null>(null)
  const ready = loading.then((module) => {
    integration.value = module?.useShopifyIntegration?.(agentId) ?? null
    return integration.value
  })

  return {
    shopifyConnected: computed(() => integration.value?.shopifyConnected.value ?? false),
    shopifyShopDomain: computed(() => integration.value?.shopifyShopDomain.value ?? ''),
    shopifyIntegrationEnabled: computed(() => integration.value?.shopifyIntegrationEnabled.value ?? false),
    checkShopifyStatus: async () => { await (await ready)?.checkShopifyStatus() },
    fetchAgentShopifyConfig: async () => { await (await ready)?.fetchAgentShopifyConfig() },
    toggleShopifyIntegration: async () => { await (await ready)?.toggleShopifyIntegration() },
    saveShopifyConfig: async () => { await (await ready)?.saveShopifyConfig() },
  }
}
