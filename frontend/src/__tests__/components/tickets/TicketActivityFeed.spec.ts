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
import TicketActivityFeed from '@/components/tickets/TicketActivityFeed.vue'
import type { TicketActivity } from '@/types/ticket'

const comment = (over: Partial<TicketActivity> = {}): TicketActivity => ({
  id: 'a1',
  ticket_id: 't1',
  activity_type: 'comment',
  actor_type: 'user',
  actor_name: 'Ada',
  body: 'Try again now',
  is_internal: false,
  created_at: '2026-12-23T10:00:00Z',
  ...over,
} as TicketActivity)

const mountFeed = (props: Record<string, unknown> = {}) =>
  mount(TicketActivityFeed, { props: { activities: [], canComment: true, isSaving: false, ...props } })

describe('TicketActivityFeed', () => {
  it.each([
    [{ canMessageCustomer: true }, 'Send to customer', 'Reply to the customer…'],
    [{ canMessageCustomer: false, recipient: 'Help desk' }, 'Send to Help desk', 'Reply to Help desk…'],
  ])('sends a comment on only when asked (%o)', async (props, label, placeholder) => {
    const wrapper = mountFeed(props)
    expect(wrapper.find('.visibility-toggle').text()).toBe(label)
    await wrapper.find('textarea').setValue('One')
    await wrapper.find('.post-btn').trigger('click')
    await wrapper.find('input[type="checkbox"]').setValue(true)
    expect(wrapper.find('textarea').attributes('placeholder')).toBe(placeholder)
    await wrapper.find('textarea').setValue('Two')
    await wrapper.find('.post-btn').trigger('click')
    // Back to a note after each one
    expect(wrapper.emitted('comment')).toEqual([['One', true], ['Two', false]])
    expect(wrapper.find<HTMLInputElement>('input[type="checkbox"]').element.checked).toBe(false)
  })

  it('takes only notes when nobody would read more', () => {
    const wrapper = mountFeed()
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('no customer linked')
  })

  it.each([
    [comment(), null, 'sent to customer'],
    [comment(), 'Help desk', 'sent to Help desk'],
    [comment({ is_internal: true }), 'Help desk', null],
    [comment({ actor_type: 'customer', actor_name: null }), 'Help desk', null],
  ])('says who a comment went to', (activity, recipient, tag) => {
    const found = mountFeed({ activities: [activity], recipient }).find('.visible-tag')
    expect(found.exists() ? found.text() : null).toBe(tag)
  })
})
