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

import { describe, expect, it, vi, beforeEach } from 'vitest'
import { defineComponent, h, nextTick, ref, type Ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import type { ChannelAccount } from '@/services/channels'

const getOrganizationAgents = vi.fn()
vi.mock('@/services/agent', () => ({ agentService: { getOrganizationAgents: () => getOrganizationAgents() } }))

import { useChannelAgentPicker } from '@/composables/useChannelAgentPicker'

const AGENTS = [{ id: 'a1', name: 'Support' }, { id: 'a2', name: 'Sales' }]

const pickerFor = async (account: Ref<ChannelAccount | null>) => {
  let picker!: ReturnType<typeof useChannelAgentPicker>
  mount(defineComponent({ setup() { picker = useChannelAgentPicker(account); return () => h('div') } }))
  await flushPromises()
  return picker
}

const connected = (agentId: string | null) => ({ id: 'acc', agent_id: agentId } as ChannelAccount)

describe('useChannelAgentPicker', () => {
  beforeEach(() => { getOrganizationAgents.mockReset().mockResolvedValue(AGENTS) })

  it('picks the first agent before the account connects, and can be left for now', async () => {
    const picker = await pickerFor(ref(null))
    expect(picker.agents.value).toEqual(AGENTS)
    expect(picker.selectedAgentId.value).toBe('a1')
    expect(picker.leaveLabel.value).toBe('Skip for now')
  })

  it('shows the agent the account already has', async () => {
    const picker = await pickerFor(ref(connected('a2')))
    expect(picker.selectedAgentId.value).toBe('a2')
    expect(picker.leaveLabel.value).toBe('Done')
  })

  it('follows the agent the server gave the account once it connects', async () => {
    const account = ref<ChannelAccount | null>(null)
    const picker = await pickerFor(account)
    account.value = connected('a2')
    await nextTick()
    expect(picker.selectedAgentId.value).toBe('a2')
    expect(picker.leaveLabel.value).toBe('Done')
  })

  it('leaves the choice open when the account has no agent', async () => {
    const picker = await pickerFor(ref(connected(null)))
    expect(picker.selectedAgentId.value).toBe('a1')
    expect(picker.leaveLabel.value).toBe('Skip for now')
  })

  it('still opens when the agents cannot be loaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    getOrganizationAgents.mockImplementation(() => Promise.reject(new Error('offline')))
    const picker = await pickerFor(ref(null))
    expect(picker.agents.value).toEqual([])
    expect(picker.selectedAgentId.value).toBe('')
  })
})
