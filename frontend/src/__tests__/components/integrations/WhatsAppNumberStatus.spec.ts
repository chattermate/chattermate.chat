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
import WhatsAppNumberStatus from '@/components/integrations/WhatsAppNumberStatus.vue'
import type { NumberStatus } from '@/services/channels'
import { ACCOUNT_LISTS } from '@/utils/channelAccountLists'
import type { ChannelAccount } from '@/services/channels'

const status = (over: Partial<NumberStatus>): NumberStatus => ({
  state: 'ready', headline: 'Ready: can reply to customers.', details: [], test_number: false, ...over,
})

const mountStatus = (over: Partial<NumberStatus>) => mount(WhatsAppNumberStatus, {
  props: { status: status(over) },
  global: { stubs: { 'font-awesome-icon': { props: ['icon'], template: '<i :data-icon="icon" />' } } },
})

describe('WhatsAppNumberStatus', () => {
  it('a test number says it only reaches the numbers added in Meta', () => {
    const wrapper = mountStatus({
      state: 'test', test_number: true,
      headline: 'Test number: can only message up to 5 numbers you add in Meta',
      details: ['Add them in your Meta app under WhatsApp, then API Setup.'],
    })
    expect(wrapper.attributes('data-state')).toBe('test')
    expect(wrapper.text()).toContain('Test number: can only message up to 5 numbers you add in Meta')
    expect(wrapper.findAll('li').map(li => li.text())).toEqual(['Add them in your Meta app under WhatsApp, then API Setup.'])
    // An icon through the component, never a bare <i class="fas">
    expect(wrapper.find('[data-icon]').attributes('data-icon')).toBe('fa-solid fa-flask')
  })

  it('a ready number shows no list when there is nothing more to say', () => {
    const wrapper = mountStatus({})
    expect(wrapper.classes()).toContain('wns-ready')
    expect(wrapper.find('ul').exists()).toBe(false)
  })

  it('the numbers list flags a test number', () => {
    const account = { id: 'a', channel_type: 'whatsapp', external_account_id: '1', is_active: true, agent_id: 'x',
      number_status: status({ state: 'test', test_number: true }) } as ChannelAccount
    expect(ACCOUNT_LISTS.whatsapp.problem(account)).toBe('Test number: only reaches numbers you add in Meta')
    expect(ACCOUNT_LISTS.whatsapp.problem({ ...account, number_status: status({}) })).toBeNull()
  })
})
