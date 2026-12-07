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

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import EmailAddressNameField from '../../../components/integrations/EmailAddressNameField.vue'
import type { EmailAddressName } from '../../../services/channels'

const { checkEmailAddressName } = vi.hoisted(() => ({ checkEmailAddressName: vi.fn() }))
vi.mock('@/services/channels', () => ({ default: { checkEmailAddressName } }))

const DOMAIN = 'in.example.chat'
const named = (name: string, more: Partial<EmailAddressName> = {}): EmailAddressName => ({
  name, address: name ? `${name}@${DOMAIN}` : '', available: true, kept: false, suffixed: false, ...more,
})

/** The fake server: 'acme' is offered for acme.com, 'taken' is taken */
const answer = ({ inbound_address = '', name = '' }: { inbound_address?: string; name?: string }) => {
  if (inbound_address === 'support@old.com') return named('oldname', { kept: true })
  if (name === 'taken') {
    return named('taken', { available: false, reason: 'taken', message: 'taken is taken.', suggestion: 'taken-2' })
  }
  if (inbound_address.endsWith('@gmail.com')) return named(name || 'shop', { suffixed: true })
  return named(name || (inbound_address.endsWith('@acme.com') ? 'acme' : 'workspace'))
}

const mountField = async (inboundAddress = '') => {
  const wrapper = mount(EmailAddressNameField, {
    props: { inboundAddress, modelValue: '', 'onUpdate:modelValue': (v: string) => wrapper.setProps({ modelValue: v }) },
  })
  await flushPromises()
  return wrapper
}

const input = (wrapper: Awaited<ReturnType<typeof mountField>>) => wrapper.find('#cc-address-name')
const hint = (wrapper: Awaited<ReturnType<typeof mountField>>) => wrapper.find('[data-testid="email-address-name-hint"]').text()
const settle = async () => {
  await vi.advanceTimersByTimeAsync(400)
  await flushPromises()
}

describe('EmailAddressNameField', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    checkEmailAddressName.mockReset().mockImplementation(async (params) => answer(params))
  })
  afterEach(() => vi.useRealTimers())

  it('offers the name the inbox would get, without sending it as a choice', async () => {
    const wrapper = await mountField()
    await wrapper.setProps({ inboundAddress: 'support@acme.com' })
    await settle()

    expect((input(wrapper).element as HTMLInputElement).value).toBe('acme')
    expect(wrapper.text()).toContain(`@${DOMAIN}`)
    expect(hint(wrapper)).toBe(`acme@${DOMAIN} is free.`)
    expect(wrapper.props('modelValue')).toBe('')
  })

  it('cleans what is typed, checks it once typing pauses, and sends it', async () => {
    const wrapper = await mountField('support@acme.com')
    checkEmailAddressName.mockClear()
    await input(wrapper).setValue('Acme Help')
    await input(wrapper).setValue('Acme Help!')
    await settle()

    expect((input(wrapper).element as HTMLInputElement).value).toBe('acme-help-')
    expect(checkEmailAddressName).toHaveBeenCalledTimes(1)
    expect(checkEmailAddressName).toHaveBeenCalledWith({ inbound_address: 'support@acme.com', name: 'acme-help-' })
    expect(wrapper.props('modelValue')).toBe('acme-help-')
  })

  it('says why a name is refused and offers a free one', async () => {
    const wrapper = await mountField('support@acme.com')
    await input(wrapper).setValue('taken')
    await settle()
    expect(hint(wrapper)).toContain('taken is taken.')

    await wrapper.find('.email-name-suggest').trigger('click')
    await flushPromises()
    expect((input(wrapper).element as HTMLInputElement).value).toBe('taken-2')
    expect(wrapper.props('modelValue')).toBe('taken-2')
    expect(hint(wrapper)).toBe(`taken-2@${DOMAIN} is free.`)
  })

  it('shows the random ending a free-mail inbox gets', async () => {
    const wrapper = await mountField('me@gmail.com')
    expect(wrapper.text()).toContain(`-xxxx@${DOMAIN}`)
    expect(hint(wrapper)).toBe(`Customers see shop-xxxx@${DOMAIN}. A few random characters are added.`)
  })

  it('shows a reconnected address as kept and sends no name', async () => {
    const wrapper = await mountField('support@old.com')
    expect(wrapper.find('[data-testid="email-address-name-kept"]').text()).toBe(`oldname@${DOMAIN}`)
    expect(input(wrapper).exists()).toBe(false)
    expect(wrapper.props('modelValue')).toBe('')
  })

  it('keeps only the latest answer when answers arrive out of order', async () => {
    let releaseSlow: (v: EmailAddressName) => void = () => {}
    const wrapper = await mountField('support@acme.com')
    checkEmailAddressName.mockImplementationOnce(() => new Promise(resolve => { releaseSlow = resolve }))
    await input(wrapper).setValue('first')
    await vi.advanceTimersByTimeAsync(400)
    await input(wrapper).setValue('taken')
    await settle()
    releaseSlow(named('first'))
    await flushPromises()

    expect(hint(wrapper)).toContain('taken is taken.')
  })

  it('shows no verdict for a name until it is checked', async () => {
    const wrapper = await mountField('support@acme.com')
    await input(wrapper).setValue('taken')
    await settle()
    expect(hint(wrapper)).toContain('taken is taken.')
    await input(wrapper).setValue('taken-x')
    expect(hint(wrapper)).not.toContain('taken is taken.')
    expect(hint(wrapper)).not.toContain('is free')
    await settle()
    expect(hint(wrapper)).toBe(`taken-x@${DOMAIN} is free.`)
  })

  it('hides itself when the server has no forwarding addresses', async () => {
    checkEmailAddressName.mockRejectedValue({ response: { status: 404 } })
    const wrapper = await mountField()
    expect(wrapper.find('[data-testid="email-address-name"]').exists()).toBe(false)
  })
})
