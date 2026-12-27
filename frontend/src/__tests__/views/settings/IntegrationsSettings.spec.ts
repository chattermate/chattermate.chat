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

import { describe, it, expect, beforeEach, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import IntegrationsSettings from '@/views/settings/IntegrationsSettings.vue'
import channelsService from '@/services/channels'
import { WORDPRESS_PLUGIN_URL } from '@/config/docs'
import { toast } from 'vue-sonner'

vi.mock('vue-router', async importOriginal => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))
vi.mock('vue-sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }))
vi.mock('@/layouts/DashboardLayout.vue', () => ({
  default: { name: 'DashboardLayout', template: '<div><slot /></div>' },
}))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    enterpriseComponent: (path?: string) => defineComponent({
      name: path ?? 'EnterpriseStub',
      emits: ['update'],
      render: () => h('div'),
    }),
    moduleImports: { integrationCards: 'IntegrationCards' },
  }),
}))
vi.mock('@/services/jira', () => ({
  checkJiraConnection: vi.fn().mockResolvedValue(false),
  getJiraAuthUrl: vi.fn(),
  disconnectJira: vi.fn(),
}))
vi.mock('@/services/shopify', () => ({
  checkShopifyConnection: vi.fn().mockResolvedValue({ connected: false }),
  getShopifyShops: vi.fn().mockResolvedValue([]),
}))
vi.mock('@/services/channels', () => ({
  default: {
    listAccounts: vi.fn().mockResolvedValue([]),
    getAccountLimits: vi.fn().mockResolvedValue({ whatsapp: 2, email: 1 }),
    disconnectEmail: vi.fn(),
  },
}))
vi.mock('@/services/crm', () => ({ default: { listConnections: vi.fn().mockResolvedValue([]) } }))

const stub = { template: '<div />' }

const mountView = async (): Promise<VueWrapper> => {
  const wrapper = mount(IntegrationsSettings, {
    global: {
      stubs: {
        TelegramConnectModal: stub,
        MetaChannelConnect: stub,
        WhatsAppTemplateManager: stub,
        ChannelAccountsModal: stub,
        ChannelConnectModal: stub,
      },
    },
  })
  await flushPromises()
  return wrapper
}

const cardNamed = (wrapper: VueWrapper, name: string) =>
  wrapper.findAll('.integration-card').find(card => card.find('.integration-name').text() === name)

describe('IntegrationsSettings: WordPress + WooCommerce card', () => {
  let wrapper: VueWrapper

  beforeEach(async () => {
    wrapper = await mountView()
  })

  it('links to the plugin on WordPress.org in a new tab', () => {
    const card = cardNamed(wrapper, 'WordPress + WooCommerce')
    expect(card).toBeDefined()
    const link = card!.find('a.int-btn-connect')
    expect(link.attributes('href')).toBe(WORDPRESS_PLUGIN_URL)
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toContain('noopener')
    expect(link.text()).toContain('Get the plugin')
  })

  it('shows no connection state, since the plugin connects from WordPress', () => {
    const card = cardNamed(wrapper, 'WordPress + WooCommerce')!
    expect(card.find('.status-badge').exists()).toBe(false)
    expect(card.find('button.int-btn-connect').exists()).toBe(false)
    expect(card.find('.int-btn-disconnect').exists()).toBe(false)
  })

  it('leaves the card out of the connected count', () => {
    const cards = wrapper.findAll('.integration-card')
    const connected = cards.filter(card => card.find('.status-badge.connected').exists()).length
    expect(wrapper.find('.int-summary').text()).toBe(`${connected}/${cards.length - 1} connected`)
  })

  it('is found by searching for WooCommerce', async () => {
    await wrapper.find('input').setValue('woocommerce')
    const names = wrapper.findAll('.integration-name').map(n => n.text())
    expect(names).toEqual(['WordPress + WooCommerce'])
  })

  it('still offers Install on the Shopify card', () => {
    const card = cardNamed(wrapper, 'Shopify')!
    expect(card.find('.status-badge.not-connected').exists()).toBe(true)
    expect(card.find('button.int-btn-connect').text()).toContain('Install')
  })
})

describe('IntegrationsSettings: WhatsApp numbers', () => {
  const numbersStub = defineComponent({
    name: 'ChannelAccountsModal',
    props: { channel: String, accounts: { type: Array, required: true }, limit: { type: Number, default: null } },
    emits: ['close', 'add', 'manage', 'disconnected'],
    setup: () => () => h('div', { class: 'numbers-stub' }),
  })
  const metaStub = defineComponent({
    name: 'MetaChannelConnect',
    props: { channel: String, existingAccount: { type: Object, default: null } },
    setup: () => () => h('div', { class: 'meta-stub' }),
  })
  const numbers = [
    { id: 'n1', channel_type: 'whatsapp', external_account_id: 'PN1', display_name: 'Sales', is_active: true },
    { id: 'n2', channel_type: 'whatsapp', external_account_id: 'PN2', display_name: 'Support', is_active: true },
  ]

  const mountWithNumbers = async () => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(numbers as never)
    const wrapper = mount(IntegrationsSettings, {
      global: {
        stubs: {
          TelegramConnectModal: stub,
          MetaChannelConnect: metaStub,
          WhatsAppTemplateManager: stub,
          ChannelAccountsModal: numbersStub,
          ChannelConnectModal: stub,
        },
      },
    })
    await flushPromises()
    await cardNamed(wrapper, 'WhatsApp')!.findAll('button').find(b => b.text() === 'Manage')!.trigger('click')
    return wrapper
  }

  it('Manage lists every number with the plan limit', async () => {
    const wrapper = await mountWithNumbers()
    const modal = wrapper.findComponent(numbersStub)

    expect(modal.exists()).toBe(true)
    expect(modal.props('channel')).toBe('whatsapp')
    expect(modal.props('accounts')).toHaveLength(2)
    expect(modal.props('limit')).toBe(2)
  })

  it('adding a number opens a blank connect form in place of the list', async () => {
    const wrapper = await mountWithNumbers()
    wrapper.findComponent(numbersStub).vm.$emit('add')
    await flushPromises()

    expect(wrapper.findComponent(numbersStub).exists()).toBe(false)
    const form = wrapper.findComponent(metaStub)
    expect(form.props('channel')).toBe('whatsapp')
    expect(form.props('existingAccount')).toBeNull()
  })

  it('managing one number opens its own connect form', async () => {
    const wrapper = await mountWithNumbers()
    wrapper.findComponent(numbersStub).vm.$emit('manage', numbers[1])
    await flushPromises()

    expect(wrapper.findComponent(metaStub).props('existingAccount')).toEqual(numbers[1])
  })

  it('reads the plan limit again when the list opens', async () => {
    vi.mocked(channelsService.getAccountLimits).mockClear()
    await mountWithNumbers()
    // Once on load, once more when Manage opened the list
    expect(channelsService.getAccountLimits).toHaveBeenCalledTimes(2)
  })

  it('warns that the card\'s Disconnect removes every number', async () => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(numbers as never)
    const wrapper = mount(IntegrationsSettings, {
      global: { stubs: { TelegramConnectModal: stub, MetaChannelConnect: stub, WhatsAppTemplateManager: stub,
        ChannelAccountsModal: stub, ChannelConnectModal: stub } },
    })
    await flushPromises()
    await cardNamed(wrapper, 'WhatsApp')!.findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')

    expect(wrapper.find('[data-testid="whatsapp-disconnect-all"]').text())
      .toBe('This disconnects all 2 WhatsApp numbers. To remove just one, use Manage.')
  })

  it('drops a disconnected number from the card', async () => {
    const wrapper = await mountWithNumbers()
    wrapper.findComponent(numbersStub).vm.$emit('disconnected', numbers[0])
    await flushPromises()

    expect(wrapper.findComponent(numbersStub).props('accounts')).toHaveLength(1)
    expect(cardNamed(wrapper, 'WhatsApp')!.text()).not.toContain('Sales')
  })
})

describe('IntegrationsSettings: email inboxes', () => {
  const listStub = defineComponent({
    name: 'ChannelAccountsModal',
    props: { channel: String, accounts: { type: Array, required: true }, limit: { type: Number, default: null } },
    emits: ['close', 'add', 'manage', 'disconnected'],
    setup: () => () => h('div', { class: 'list-stub' }),
  })
  const channelStub = defineComponent({
    name: 'ChannelConnectModal',
    props: { channel: String, existingAccount: { type: Object, default: null } },
    setup: () => () => h('div', { class: 'channel-stub' }),
  })
  const inboxes = [
    { id: 'e1', channel_type: 'email', external_account_id: 'support@acme.test', display_name: 'support@acme.test', is_active: true, agent_id: 'ag1' },
    { id: 'e2', channel_type: 'email', external_account_id: 'sales@acme.test', display_name: 'sales@acme.test', is_active: true, agent_id: 'ag1' },
  ]

  const mountWithInboxes = async () => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(inboxes as never)
    const wrapper = mount(IntegrationsSettings, {
      global: {
        stubs: {
          TelegramConnectModal: stub, MetaChannelConnect: stub, WhatsAppTemplateManager: stub,
          ChannelAccountsModal: listStub, ChannelConnectModal: channelStub,
        },
      },
    })
    await flushPromises()
    await cardNamed(wrapper, 'Email')!.findAll('button').find(b => b.text() === 'Manage')!.trigger('click')
    await flushPromises()
    return wrapper
  }

  it('Manage lists every inbox with the plan limit', async () => {
    const wrapper = await mountWithInboxes()
    const list = wrapper.findComponent(listStub)

    expect(list.props('channel')).toBe('email')
    expect(list.props('accounts')).toHaveLength(2)
    expect(list.props('limit')).toBe(1)
  })

  it('adding an inbox opens a blank email form in place of the list', async () => {
    const wrapper = await mountWithInboxes()
    wrapper.findComponent(listStub).vm.$emit('add')
    await flushPromises()

    expect(wrapper.findComponent(listStub).exists()).toBe(false)
    const form = wrapper.findComponent(channelStub)
    expect(form.props('channel')).toBe('email')
    expect(form.props('existingAccount')).toBeNull()
  })

  it('managing one inbox opens its own settings', async () => {
    const wrapper = await mountWithInboxes()
    wrapper.findComponent(listStub).vm.$emit('manage', inboxes[1])
    await flushPromises()

    expect(wrapper.findComponent(channelStub).props('existingAccount')).toEqual(inboxes[1])
  })

  it('closes the list once its last inbox is disconnected', async () => {
    const wrapper = await mountWithInboxes()
    wrapper.findComponent(listStub).vm.$emit('disconnected', inboxes[0])
    await flushPromises()
    expect(wrapper.findComponent(listStub).props('accounts')).toHaveLength(1)

    wrapper.findComponent(listStub).vm.$emit('disconnected', inboxes[1])
    await flushPromises()
    expect(wrapper.findComponent(listStub).exists()).toBe(false)
  })

  it('warns that the card\'s Disconnect removes every inbox', async () => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(inboxes as never)
    const wrapper = mount(IntegrationsSettings, {
      global: { stubs: { TelegramConnectModal: stub, MetaChannelConnect: stub, WhatsAppTemplateManager: stub,
        ChannelAccountsModal: stub, ChannelConnectModal: stub } },
    })
    await flushPromises()
    await cardNamed(wrapper, 'Email')!.findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')

    expect(wrapper.find('[data-testid="email-disconnect-all"]').text())
      .toBe('This disconnects all 2 email inboxes. To remove just one, use Manage.')
  })

  it('keeps only the inboxes still connected when Disconnect fails part-way', async () => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(inboxes as never)
    vi.mocked(channelsService.disconnectEmail)
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce({ response: { data: { detail: "We couldn't disconnect the inbox. Try again." } } })
    const wrapper = mount(IntegrationsSettings, {
      global: { stubs: { TelegramConnectModal: stub, MetaChannelConnect: stub, WhatsAppTemplateManager: stub,
        ChannelAccountsModal: listStub, ChannelConnectModal: channelStub } },
    })
    await flushPromises()
    await cardNamed(wrapper, 'Email')!.findAll('button').find(b => b.text() === 'Disconnect')!.trigger('click')
    await wrapper.findAll('.btn-disconnect').find(b => b.text() === 'Disconnect Email')!.trigger('click')
    await flushPromises()

    expect(toast.error).toHaveBeenCalledWith("We couldn't disconnect the inbox. Try again.")
    await cardNamed(wrapper, 'Email')!.findAll('button').find(b => b.text() === 'Manage')!.trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(listStub).props('accounts')).toEqual([inboxes[1]])
  })
})

describe('IntegrationsSettings: accounts no agent answers', () => {
  const metaStub = defineComponent({
    name: 'MetaChannelConnect',
    props: { channel: String, existingAccount: { type: Object, default: null } },
    setup: () => () => h('div', { class: 'meta-stub' }),
  })
  const channelStub = defineComponent({
    name: 'ChannelConnectModal',
    props: { channel: String, existingAccount: { type: Object, default: null } },
    setup: () => () => h('div', { class: 'channel-stub' }),
  })
  const page = (id: string, agent_id: string | null, display_name = `Page ${id}`) => ({
    id, channel_type: 'messenger', external_account_id: `P${id}`, display_name, is_active: true, agent_id,
  })

  const mountWith = async (accounts: object[]) => {
    vi.mocked(channelsService.listAccounts).mockResolvedValueOnce(accounts as never)
    const wrapper = mount(IntegrationsSettings, {
      global: {
        stubs: {
          TelegramConnectModal: stub,
          MetaChannelConnect: metaStub,
          WhatsAppTemplateManager: stub,
          ChannelAccountsModal: stub,
          ChannelConnectModal: channelStub,
        },
      },
    })
    await flushPromises()
    return wrapper
  }

  it('warns on the card that messages are not answered', async () => {
    const wrapper = await mountWith([page('1', null)])
    expect(wrapper.find('[data-testid="no-agent-messenger"]').text())
      .toContain("No agent: messages wait in your inbox.")
  })

  it('names only the Pages without an agent', async () => {
    const wrapper = await mountWith([page('1', 'ag1', 'Shop'), page('2', null, 'Demo')])
    expect(wrapper.find('[data-testid="no-agent-messenger"]').text())
      .toContain("No agent on Demo: messages wait in your inbox.")
  })

  it('Assign agent opens the Page that has none', async () => {
    const accounts = [page('1', 'ag1'), page('2', null)]
    const wrapper = await mountWith(accounts)
    await wrapper.find('[data-testid="no-agent-messenger"] button').trigger('click')
    await flushPromises()

    const form = wrapper.findComponent(metaStub)
    expect(form.props('channel')).toBe('messenger')
    expect(form.props('existingAccount')).toEqual(accounts[1])
  })

  it('Assign agent on an email inbox opens its agent picker', async () => {
    const inbox = { id: 'e1', channel_type: 'email', external_account_id: 'help@acme.test',
      display_name: 'help@acme.test', is_active: true, agent_id: null }
    const wrapper = await mountWith([inbox])
    await wrapper.find('[data-testid="no-agent-email"] button').trigger('click')
    await flushPromises()

    expect(wrapper.findComponent(channelStub).props('existingAccount')).toEqual(inbox)
  })

  it('shows no warning once every account has an agent', async () => {
    const wrapper = await mountWith([page('1', 'ag1')])
    expect(wrapper.find('[data-testid="no-agent-messenger"]').exists()).toBe(false)
  })
})

describe('IntegrationsSettings: cards added by a component of the page', () => {
  const addCard = async (fields = {}) => {
    const wrapper = await mountView()
    const actions = { connectAction: vi.fn(), manageAction: vi.fn(), disconnectAction: vi.fn() }
    const card = {
      id: 'added', name: 'Added', description: 'An added card', logo: '/added.svg', category: 'REMOTE SUPPORT',
      connected: true, confirmsDisconnect: true, ...actions, ...fields,
    }
    wrapper.findComponent({ name: 'IntegrationCards' }).vm.$emit('update', [card])
    await flushPromises()
    return { wrapper, card: cardNamed(wrapper, 'Added')!, actions }
  }

  it('lists, counts and finds them like the others', async () => {
    const { wrapper, card } = await addCard()
    expect(card.find('.status-badge.connected').exists()).toBe(true)
    await wrapper.find('input').setValue('remote support')
    expect(wrapper.findAll('.integration-name').map(n => n.text())).toEqual(['Added'])
  })

  it('leaves Manage and the disconnect confirmation to them', async () => {
    const { wrapper, card, actions } = await addCard()
    await card.find('.int-btn-manage').trigger('click')
    await card.find('.int-btn-disconnect').trigger('click')
    expect(actions.manageAction).toHaveBeenCalledOnce()
    expect(actions.disconnectAction).toHaveBeenCalledOnce()
    expect(wrapper.find('.disconnect-modal').exists()).toBe(false)
  })

  it('offers Connect while one is not connected', async () => {
    const { card, actions } = await addCard({ connected: false })
    await card.find('.int-btn-connect').trigger('click')
    expect(actions.connectAction).toHaveBeenCalledOnce()
  })
})
