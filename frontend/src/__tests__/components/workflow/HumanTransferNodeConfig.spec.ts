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

import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import HumanTransferNodeConfig from '@/components/workflow/nodes/HumanTransferNodeConfig.vue'

const groups = [
  { id: 'g-billing', name: 'Billing' },
  { id: 'g-tech', name: 'Tech' },
]

const mountConfig = (props: Record<string, unknown> = {}) =>
  mount(HumanTransferNodeConfig, {
    props: {
      modelValue: { transfer_group_id: '', transfer_message: '' },
      validationErrors: {},
      userGroups: groups,
      loadingGroups: false,
      ...props,
    },
    global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
  })

const optionLabels = (wrapper: ReturnType<typeof mountConfig>) =>
  wrapper.findAll('#transfer-group option').map((option) => option.text())

describe('HumanTransferNodeConfig', () => {
  it("offers the org's teams after the agent's default team", () => {
    expect(optionLabels(mountConfig())).toEqual(["The agent's default team", 'Billing', 'Tech'])
  })

  it('saves the chosen team as transfer_group_id', async () => {
    const wrapper = mountConfig({ modelValue: { transfer_group_id: '', transfer_message: 'Hold on' } })

    await wrapper.find('#transfer-group').setValue('g-tech')

    expect(wrapper.emitted('update:model-value')?.at(-1)).toEqual([
      { transfer_group_id: 'g-tech', transfer_message: 'Hold on' },
    ])
  })

  it("choosing the default team clears the saved one", async () => {
    const wrapper = mountConfig({ modelValue: { transfer_group_id: 'g-billing', transfer_message: '' } })
    expect((wrapper.find('#transfer-group').element as HTMLSelectElement).value).toBe('g-billing')

    await wrapper.find('#transfer-group').setValue('')

    expect(wrapper.emitted('update:model-value')?.at(-1)).toEqual([
      { transfer_group_id: '', transfer_message: '' },
    ])
  })

  it('shows a saved team that was deleted instead of passing it off as the default', () => {
    const wrapper = mountConfig({ modelValue: { transfer_group_id: 'g-gone', transfer_message: '' } })

    expect(optionLabels(wrapper)).toContain('Deleted team')
    expect((wrapper.find('#transfer-group').element as HTMLSelectElement).value).toBe('g-gone')
  })

  it('points to creating a team when the org has none', () => {
    const wrapper = mountConfig({ userGroups: [] })

    expect(optionLabels(wrapper)).toEqual(["The agent's default team"])
    expect(wrapper.text()).toContain('Create a team')
  })

  it('keeps a saved team, not "Deleted team", when the teams failed to load', () => {
    const wrapper = mountConfig({
      userGroups: [], groupsLoadFailed: true,
      modelValue: { transfer_group_id: 'g-tech', transfer_message: '' },
    })

    expect(optionLabels(wrapper)).toEqual(["The agent's default team", 'Saved team'])
    expect((wrapper.find('#transfer-group').element as HTMLSelectElement).value).toBe('g-tech')
    expect(wrapper.text()).toContain("Couldn't load your teams")
    expect(wrapper.text()).not.toContain('Create a team')
  })

  it('waits for the teams to load', () => {
    const wrapper = mountConfig({ loadingGroups: true, modelValue: { transfer_group_id: 'g-tech', transfer_message: '' } })

    expect(wrapper.find('#transfer-group').exists()).toBe(false)
    expect(wrapper.text()).toContain('Loading teams')
  })
})
