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
import { mount } from '@vue/test-utils'
import AgentPlacementNotice from '@/components/agent/AgentPlacementNotice.vue'
import { shopifyAppUrl } from '@/utils/shopifyAdmin'

describe('AgentPlacementNotice', () => {
  it('points an agent without a store to the install code', async () => {
    const wrapper = mount(AgentPlacementNotice)
    expect(wrapper.text()).not.toContain('Shopify')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('open-install')).toHaveLength(1)
  })

  it('names the Shopify store it serves and opens the app there', () => {
    const shopDomain = 'snow-store.myshopify.com'
    const wrapper = mount(AgentPlacementNotice, { props: { shopDomain } })
    expect(wrapper.text()).toContain('Connected to Shopify')
    expect(wrapper.text()).toContain(shopDomain)
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.get('a').attributes()).toMatchObject({ href: shopifyAppUrl(shopDomain), target: '_blank' })
  })
})
