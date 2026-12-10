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

// While Meta blocks a WhatsApp number, the inbox says so above the list and
// leads to the fix; it can't be dismissed, and goes once the number delivers.
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import WhatsAppBlockedNotice from '@/components/inbox/WhatsAppBlockedNotice.vue'
import type { ChannelAccount, SendProblemAdvice } from '@/services/channels'

const advice: SendProblemAdvice = {
  code: '141006',
  title: 'Meta needs a payment method on your WhatsApp account',
  meta_side: 'This is a setting in your Meta account, not a ChatterMate issue.',
  meta_message: 'There is an error with the payment method.',
  steps: ['Open business.facebook.com.', 'Go to Billing and payments, then Accounts.'],
  notes: ["Your Meta business isn't verified. That only limits starting new chats, not replies."],
  action_label: 'Open Meta billing',
  action_url: 'https://business.facebook.com/billing_hub/accounts',
  help_url: 'https://docs.chattermate.chat/features/channels/whatsapp-replies-not-delivered',
  reconnect: false,
}

const number = (id: string, overrides: Partial<ChannelAccount> = {}): ChannelAccount => ({
  id, channel_type: 'whatsapp', external_account_id: `PN${id}`, display_name: `Shop ${id}`,
  is_active: true, ...overrides,
})
const blocked = (id: string) => number(id, { send_problem: advice.meta_message, send_problem_advice: advice })

const mountNotice = (accounts: ChannelAccount[]) => mount(WhatsAppBlockedNotice, {
  props: { accounts },
  global: { stubs: { 'font-awesome-icon': true, teleport: true } },
})

describe('WhatsAppBlockedNotice', () => {
  it('shows nothing while every number can send', () => {
    expect(mountNotice([number('1')]).find('[data-testid="whatsapp-blocked-strip"]').exists()).toBe(false)
  })

  it('names the blocked number and says the fix is in Meta, with no way to dismiss it', () => {
    const strip = mountNotice([number('1'), blocked('2')]).find('[data-testid="whatsapp-blocked-strip"]')

    expect(strip.text()).toContain('Meta is blocking WhatsApp replies from Shop 2.')
    expect(strip.text()).toContain('This is a setting in your Meta account, not a ChatterMate issue.')
    expect(strip.findAll('button').map(b => b.text())).toEqual(['How to fix'])
  })

  it('a test number is limited, not blocked', () => {
    const test = number('3', { send_problem: 'not in allowed list', send_problem_advice: { ...advice, code: '131030' } })
    const strip = (accounts: ChannelAccount[]) => mountNotice(accounts).find('[data-testid="whatsapp-blocked-strip"]').text()

    expect(strip([test])).toContain("Meta test numbers can't message your customers: Shop 3.")
    expect(strip([test])).not.toContain('Meta is blocking')
    // Beside a blocked one, each gets its own line
    expect(strip([blocked('2'), test])).toContain('Meta is blocking WhatsApp replies from Shop 2.')
    expect(strip([blocked('2'), test])).toContain("Meta test numbers can't message your customers: Shop 3.")
  })

  it('opens the steps for each blocked number', async () => {
    const wrapper = mountNotice([blocked('1'), blocked('2')])

    await wrapper.find('.wab-cta').trigger('click')

    expect(wrapper.findAll('.spg')).toHaveLength(2)
    expect(wrapper.findAll('.wab-name').map(h => h.text())).toEqual(['Shop 1', 'Shop 2'])
    expect(wrapper.find('.spg').text()).toContain('Billing and payments')
    // Agents can't reconnect from the inbox
    expect(wrapper.find('.spg button').exists()).toBe(false)
  })

  it('leaves an expired number to its reconnect warning', () => {
    const expired = number('1', { needs_reconnect: true, send_problem_advice: advice })
    expect(mountNotice([expired]).find('[data-testid="whatsapp-blocked-strip"]').exists()).toBe(false)
  })
})
