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
import AgentChannelBadges from '@/components/agent/AgentChannelBadges.vue'

const labels = (channels?: string[]) =>
  mount(AgentChannelBadges, { props: { channels } }).findAll('.agent-channel').map((badge) => badge.text())

describe('AgentChannelBadges', () => {
  it('shows the website chat alone when nothing else is connected or known', () => {
    expect(labels()).toEqual(['Web chat'])
    expect(labels([])).toEqual(['Web chat'])
  })

  it('names each connected channel', () => {
    expect(labels(['shopify', 'whatsapp'])).toEqual(['Web chat', 'Shopify', 'WhatsApp'])
  })
})
