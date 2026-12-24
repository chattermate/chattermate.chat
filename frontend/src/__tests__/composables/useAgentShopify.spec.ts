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

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

const loadModule = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({ loadModule, moduleImports: { shopifyIntegration: 'shopify' } }),
}))

/** The module as it loads: each agent's store turns up connected once checked. */
function storeModule() {
  const shopifyConnected = ref(false)
  const shopifyIntegrationEnabled = ref(false)
  return {
    useShopifyIntegration: vi.fn(() => ({
      shopifyConnected,
      shopifyShopDomain: ref('snow-store.myshopify.com'),
      shopifyIntegrationEnabled,
      checkShopifyStatus: async () => { shopifyConnected.value = true },
      fetchAgentShopifyConfig: vi.fn(),
      toggleShopifyIntegration: async () => { shopifyIntegrationEnabled.value = !shopifyIntegrationEnabled.value },
      saveShopifyConfig: vi.fn(),
    })),
  }
}

/** The composable as a freshly opened page has it */
const openAgent = async () => (await import('@/composables/useAgentShopify')).useAgentShopify('agent-1')

describe('useAgentShopify', () => {
  beforeEach(() => {
    vi.resetModules()
    loadModule.mockReset()
  })

  it('finds the store when its module arrives after the agent opened', async () => {
    let arrive!: (module: unknown) => void
    loadModule.mockReturnValue(new Promise((resolve) => { arrive = resolve }))
    const shopify = await openAgent()
    const checked = shopify.checkShopifyStatus()
    expect(shopify.shopifyConnected.value).toBe(false)

    const module = storeModule()
    arrive(module)
    await checked

    expect(module.useShopifyIntegration).toHaveBeenCalledWith('agent-1')
    expect(shopify.shopifyConnected.value).toBe(true)
    expect(shopify.shopifyShopDomain.value).toBe('snow-store.myshopify.com')
  })

  it("switches the agent's store on through the module", async () => {
    loadModule.mockResolvedValue(storeModule())
    const shopify = await openAgent()
    await shopify.toggleShopifyIntegration()
    expect(shopify.shopifyIntegrationEnabled.value).toBe(true)
  })

  it('has no store without the module', async () => {
    loadModule.mockResolvedValue(null)
    const shopify = await openAgent()
    await shopify.checkShopifyStatus()
    expect(shopify.shopifyConnected.value).toBe(false)
    expect(shopify.shopifyShopDomain.value).toBe('')
  })
})
