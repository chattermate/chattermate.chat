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

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { defineComponent, h, inject, nextTick, ref, shallowRef } from 'vue'
import { COMPOSER_HANDLE } from '@/components/inbox/composerHandle'
import { INBOX_HELP_CENTER, provideInboxHelpCenter, type InboxHelpCenter } from '@/components/inbox/inboxHelpCenter'
import ThreadHeader from '@/components/inbox/ThreadHeader.vue'
import ThreadBanner from '@/components/inbox/ThreadBanner.vue'
import HandoverSummaryCard from '@/components/inbox/HandoverSummaryCard.vue'
import ThreadMessage from '@/components/inbox/ThreadMessage.vue'
import ActionMenu from '@/components/common/ActionMenu.vue'
import DetailsPanel from '@/components/inbox/DetailsPanel.vue'
import ThreadComposer from '@/components/inbox/ThreadComposer.vue'
import ThreadNote from '@/components/inbox/ThreadNote.vue'
import { useComposerDrafts } from '@/components/inbox/composerDrafts'
import type { ChatDetail, Message } from '@/types/chat'

const people = vi.hoisted(() => ({ getPerson: vi.fn() }))
vi.mock('@/services/people', () => ({ peopleService: people }))
const admin = vi.hoisted(() => ({ yes: true }))
vi.mock('@/utils/permissions', () => ({
  permissionChecks: { canViewTickets: () => false, canViewPeople: () => true, canManageOrganization: () => admin.yes },
}))
vi.mock('@/services/user', () => ({ userService: { getUserId: () => 'me' } }))
// The composer's help center button: shown only when the help center has articles
const helpCenter = vi.hoisted(() => ({ hasArticles: false }))
vi.mock('@/composables/useHelpCenterArticlesAvailable', async () => {
  const { ref: vueRef } = await import('vue')
  return { useHelpCenterArticlesAvailable: () => ({ available: vueRef(helpCenter.hasArticles) }) }
})
const screen = vi.hoisted(() => ({ mobile: false, touch: false }))
vi.mock('@/composables/useBreakpoint', async () => {
  const { ref: vueRef } = await import('vue')
  return {
    useBreakpoint: () => ({
      isMobile: vueRef(screen.mobile), isTablet: vueRef(screen.mobile), isBelowWide: vueRef(false),
      hasTouchKeyboard: vueRef(screen.touch),
    }),
  }
})
// The open-source build: every enterprise slot renders nothing
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: false,
    moduleImports: {},
    enterpriseComponent: () => ({ render: () => null }),
  }),
}))

const NOW = new Date('2026-11-13T12:00:00Z')
const ago = (m: number) => new Date(NOW.getTime() - m * 60_000).toISOString()

const chat = (fields: Partial<ChatDetail> = {}): ChatDetail => ({
  session_id: 's1',
  customer: { id: 'c1', email: 'maya@example.com', full_name: 'Maya Richter', phone: '+49 30 1234' },
  agent: { id: 'a1', name: 'Shop bot', display_name: 'Shop assistant', ai_replies_enabled: true },
  messages: [],
  created_at: ago(30),
  updated_at: ago(6),
  user_id: null,
  group_id: null,
  status: 'transferred',
  channel: 'whatsapp',
  handed_over_at: ago(6),
  transfer_reason: 'KNOWLEDGE_GAP',
  ...fields,
})

describe('ThreadHeader', () => {
  const mountHeader = (props: Record<string, unknown> = {}) =>
    mount(ThreadHeader, {
      props: { chat: chat(), currentUserId: 'me', detailsOpen: true, assignees: null, moreActions: [], canClose: false, showBack: false, ...props },
    })

  it('names the customer, the channel and what it is about', () => {
    const wrapper = mountHeader({ chat: chat({ title: 'Refund for order' }) })
    expect(wrapper.find('h2').text()).toBe('Maya Richter')
    expect(wrapper.find('.subtitle').text()).toBe('WhatsApp · Refund for order')
  })

  it('says who has it, and opens the assignee menu only when the viewer may assign', async () => {
    expect(mountHeader().find('.assignee.static').attributes('aria-label')).toBe('Assignee: Unassigned')
    const held = mountHeader({
      chat: chat({ status: 'open', user_id: 'asha', user_name: 'Asha' }),
      assignees: [{ id: 'asha', label: 'Asha', checked: true }, { id: 'me', label: 'Me (you)', checked: false }],
    })
    const trigger = held.find('button[aria-haspopup="menu"]')
    expect(trigger.attributes('aria-label')).toBe('Assignee: Asha. Change assignee')

    await trigger.trigger('click')
    await held.findAll('[role="menuitemradio"]')[1].trigger('click')
    expect(held.emitted('assign')).toEqual([['me']])
  })

  it('offers Close only to whoever holds it, and toggles the details', async () => {
    expect(mountHeader().find('.close-btn').exists()).toBe(false)
    const wrapper = mountHeader({ canClose: true })
    await wrapper.find('.close-btn').trigger('click')
    const toggle = wrapper.find('.details-toggle')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    await toggle.trigger('click')
    expect(wrapper.emitted('close-chat')).toHaveLength(1)
    expect(wrapper.emitted('toggle-details')).toHaveLength(1)
  })
})

describe('ThreadBanner', () => {
  const mountBanner = (fields: Partial<ChatDetail> = {}, props: Record<string, unknown> = {}) =>
    mount(ThreadBanner, {
      props: { chat: chat(fields), currentUserId: 'me', now: NOW, canManage: true, assignees: [{ id: 'asha', label: 'Asha' }], busy: false, ...props },
    })

  it('waiting: for how long, who handed it over, take over or assign', async () => {
    const wrapper = mountBanner()
    expect(wrapper.text()).toContain('Maya Richter has been waiting 6 minutes.')
    expect(wrapper.text()).toContain('Shop assistant handed this over.')
    expect(wrapper.find('.waiting').classes()).not.toContain('late')

    await wrapper.find('.btn.primary').trigger('click')
    await wrapper.find('button[aria-haspopup="menu"]').trigger('click')
    await wrapper.find('[role="menuitem"]').trigger('click')
    expect(wrapper.emitted('take-over')).toHaveLength(1)
    expect(wrapper.emitted('assign')).toEqual([['asha']])
  })

  it('waiting long is late, and an agent without AI was never handed over', () => {
    expect(mountBanner({ handed_over_at: ago(30) }).find('.waiting').classes()).toContain('late')
    const human = mountBanner({ status: 'open', handed_over_at: null, updated_at: ago(2), agent: { id: 'a', name: 'Desk', display_name: null, ai_replies_enabled: false } })
    expect(human.text()).toContain('Nobody has picked it up yet.')
  })

  it('closed: whoever may manage chats can reopen it', async () => {
    const wrapper = mountBanner({ status: 'closed' }, { canManage: true })
    expect(wrapper.text()).toContain('This conversation is closed')
    await wrapper.find('button').trigger('click')
    expect(wrapper.find('button').text()).toBe('Reopen')
    expect(wrapper.emitted('reopen')).toHaveLength(1)
  })

  it("yours: the AI is paused, and can have it back", async () => {
    const wrapper = mountBanner({ status: 'open', user_id: 'me' })
    expect(wrapper.text()).toContain('Shop assistant is paused while you handle this chat')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('release')).toHaveLength(1)
  })

  describe('paused: the team answers from the phone', () => {
    const paused = (until: string, fields = {}) =>
      mountBanner({ status: 'open', ai_paused_until: until, ...fields })

    it('says until when, and hands it back or takes it over', async () => {
      const wrapper = paused(new Date(Date.now() + 3 * 3600_000).toISOString())
      expect(wrapper.text()).toContain('Your team is answering from WhatsApp. Shop assistant is paused until')
      await wrapper.findAll('button')[0].trigger('click')
      await wrapper.findAll('button')[1].trigger('click')
      expect(wrapper.findAll('button').map(b => b.text())).toEqual(['Hand back to AI', 'Take over chat'])
      expect(wrapper.emitted('release')).toHaveLength(1)
      expect(wrapper.emitted('take-over')).toHaveLength(1)
    })

    it('without an end says who ends it', () => {
      expect(paused('9999-12-31T00:00:00Z').text()).toContain('is paused until you hand it back')
    })

    it('with no AI to go back to only offers taking it over', () => {
      const wrapper = paused('9999-12-31T00:00:00Z', { agent: { ...chat().agent, ai_replies_enabled: false } })
      expect(wrapper.findAll('button').map(b => b.text())).toEqual(['Take over chat'])
      expect(wrapper.text()).not.toContain('paused')
    })
  })

  it("the AI's: take it over or hand it to the team; nothing to do on someone else's or a closed one", async () => {
    const ai = mountBanner({ status: 'open', handed_over_at: null })
    const [handToTeam, takeOver] = ai.findAll('button')
    await handToTeam.trigger('click')
    await takeOver.trigger('click')
    expect(ai.emitted('route-to-team')).toHaveLength(1)
    expect(ai.emitted('take-over')).toHaveLength(1)

    expect(mountBanner({ status: 'open', user_id: 'asha', user_name: 'Asha' }).text()).toBe('Asha is handling this chat')
    expect(mountBanner({ status: 'closed' }, { canManage: false }).find('button').exists()).toBe(false)
  })

  it('offers no actions to someone who may not take chats over', () => {
    expect(mountBanner({}, { canManage: false, assignees: null }).find('button').exists()).toBe(false)
  })
})

describe('HandoverSummaryCard', () => {
  const mountCard = (props: Record<string, unknown> = {}) =>
    mount(HandoverSummaryCard, {
      props: { agentName: 'Shop assistant', reason: 'KNOWLEDGE_GAP', summary: 'Wants a refund.', handedOverAt: ago(6), knowledgeLink: '/faq?question=Refund', ...props },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })

  it('says who handed over and why, with the summary as text', () => {
    const wrapper = mountCard()
    expect(wrapper.find('.handover-line').text()).toContain('Shop assistant handed over')
    expect(wrapper.find('.handover-line').text()).toContain('No answer in knowledge')
    expect(wrapper.find('.summary').text()).toBe('Wants a refund.')
  })

  it('puts its actions slot in place of the plain knowledge link, and shows a newer summary', () => {
    const wrapper = mount(HandoverSummaryCard, {
      props: { agentName: 'Shop assistant', summary: 'Wants a refund.', knowledgeLink: '/faq?question=Refund', latestSummary: 'Refund sent.' },
      slots: { actions: () => h('button', { class: 'refresh' }, 'Refresh') },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
    expect(wrapper.find('.refresh').exists()).toBe(true)
    expect(wrapper.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(wrapper.find('.summary').text()).toBe('Refund sent.')
    expect(wrapper.find('.card-title').text()).toContain('updated just now')
  })

  it('reads a summary of "- " lines as a list', () => {
    const wrapper = mountCard({ summary: '- Wants a refund\n- Delivered to Berlin' })
    expect(wrapper.findAll('.points li').map((l) => l.text())).toEqual(['Wants a refund', 'Delivered to Berlin'])
  })

  it('links to the knowledge editor only for someone who can edit it', () => {
    expect(mountCard().findComponent(RouterLinkStub).props('to')).toBe('/faq?question=Refund')
    expect(mountCard({ knowledgeLink: null }).findComponent(RouterLinkStub).exists()).toBe(false)
  })
})

describe('ThreadMessage', () => {
  const improve = vi.fn()
  const mountMessage = (message: Partial<Message>, props: Record<string, unknown> = {}) =>
    mount(ThreadMessage, {
      props: {
        message: { message: 'Hello', message_type: 'user', created_at: ago(1), session_id: 's1', timeAgo: '1 minute ago', ...message },
        customerName: 'Maya Richter',
        agentName: 'Shop assistant',
        currentUserId: 'me',
        improve,
        downloadUrl: (u: string) => u,
        fileSize: () => '1 KB',
        ...props,
      },
      global: { stubs: { RouterLink: RouterLinkStub, 'font-awesome-icon': true } },
    })

  it('names the product the visitor picked before asking, and nothing for the store in general', () => {
    const tag = (about?: object) => mountMessage({ attributes: about ? { about } : {} }).find('.message-tag')
    expect(tag({ kind: 'product', handle: 'linen-shirt', title: 'Linen shirt' }).text()).toContain('Linen shirt')
    expect(tag({ kind: 'product', handle: 'linen-shirt' }).text()).toBe('About linen-shirt')
    expect(tag({ kind: 'store' }).exists()).toBe(false)
    expect(tag().exists()).toBe(false)
  })

  it('the customer on the left with their initials', () => {
    const wrapper = mountMessage({})
    expect(wrapper.find('.message').classes()).toEqual(expect.arrayContaining(['customer', 'user']))
    expect(wrapper.find('.avatar').text()).toBe('MR')
    expect(wrapper.text()).not.toContain('Improve this answer')
  })

  it('the AI labelled as such, with a way to improve its answer', async () => {
    const wrapper = mountMessage({ message_type: 'bot' })
    expect(wrapper.find('.ai-who').text()).toBe('Shop assistant · AI')
    const button = wrapper.findAll('button').find((b) => b.text() === 'Improve this answer')!
    await button.trigger('click')
    expect(improve).toHaveBeenCalledOnce()
    expect(mountMessage({ message_type: 'bot' }, { improve: null }).text()).not.toContain('Improve this answer')
  })

  it('a reply from the team: You for yours, their name for a teammate', () => {
    expect(mountMessage({ message_type: 'agent', user_id: 'me' }).find('.team-who').text()).toBe('You')
    expect(mountMessage({ message_type: 'agent', client_id: 'c-1' }).find('.team-who').text()).toBe('You')
    expect(mountMessage({ message_type: 'agent', user_id: 'asha', user_name: 'Asha' }).find('.team-who').text()).toBe('Asha')
    expect(mountMessage({ message_type: 'agent', user_id: 'asha' }).find('.team-who').text()).toBe('Teammate')
  })

  it('a reply sent from the phone: the team\'s, and says where it was sent', () => {
    const wrapper = mountMessage({ message_type: 'agent', user_id: null, user_name: null, attributes: { source: 'phone' } })
    expect(wrapper.text()).toContain('Your team')
    expect(wrapper.html()).toContain('Sent from the WhatsApp app')
  })

  it('someone else in a shared thread: their name and initials, not the customer\'s', () => {
    const colleague = mountMessage({ attributes: { thread_author: { id: 'U2', name: 'Grace Hopper' } } })
    expect(colleague.find('.message-tag').text()).toBe('From Grace Hopper')
    expect(colleague.find('.avatar').text()).toBe('GH')
    const earlier = mountMessage({ attributes: { thread_author: { id: 'U2', name: 'Grace Hopper' }, thread_history: true } })
    expect(earlier.find('.message-tag').text()).toBe('Earlier in the thread · Grace Hopper')
    expect(mountMessage({}).find('.message-tag').exists()).toBe(false)
  })

  it('a system line centred, and a failed delivery said plainly', () => {
    expect(mountMessage({ message_type: 'system', message: 'Chat ended' }).find('.system-line').text()).toBe('Chat ended')
    expect(mountMessage({ message_type: 'agent', user_id: 'me', attributes: { delivery_status: 'failed' } }).find('.delivery-failed').text()).toBe('Not delivered')
  })

  it('a reply Meta blocked says so and links to the fix', () => {
    const blocked = mountMessage({
      message_type: 'bot',
      attributes: { delivery_status: 'Business account has been locked.', delivery_blocked: true },
    }).find('.delivery-failed')
    expect(blocked.text()).toContain('Not delivered: Meta blocked this reply')
    expect(blocked.find('a').attributes('href')).toBe('https://docs.chattermate.chat/features/channels/whatsapp-replies-not-delivered')
  })

  it('a failed reply says why and what to do, with a link to the fix', () => {
    const wrapper = mountMessage({
      message_type: 'bot',
      attributes: {
        delivery_status: '(#131030) Recipient phone number not in allowed list',
        delivery_advice: {
          reason: "This is Meta's test number, and it can only message numbers you add in Meta.",
          fix: 'Add this customer in your Meta app.',
          scope: 'number', code: '131030', help_url: 'https://docs.example/fix',
          action_label: 'Open Meta apps', action_url: 'https://developers.facebook.com/apps/',
        },
      },
    })
    expect(wrapper.find('.delivery-failed').text()).toBe('Not delivered')
    const note = wrapper.find('.delivery-note')
    expect(note.text()).toContain("This is Meta's test number")
    expect(note.text()).toContain('Add this customer in your Meta app.')
    const links = note.findAll('a').map(a => [a.text(), a.attributes('href')])
    expect(links).toEqual([['Open Meta apps', 'https://developers.facebook.com/apps/'], ['How to fix', 'https://docs.example/fix']])
  })

  it('a test number offers connecting your own, to whoever can, then the test list', () => {
    const message = {
      message_type: 'bot',
      attributes: {
        delivery_status: '(#131030) Recipient phone number not in allowed list',
        delivery_advice: {
          reason: "This is a Meta test number, so it can't message your customers.",
          fix: 'Connect your own WhatsApp number to reply to everyone.',
          scope: 'number', code: '131030',
          action_label: 'Connect your number', action_url: '/settings/integrations?connect=whatsapp',
          help_label: 'Open Meta test list', help_url: 'https://developers.facebook.com/apps/',
        },
      },
    }
    const own = mountMessage(message).find('.delivery-note').findComponent(RouterLinkStub)
    expect([own.text(), own.props('to')]).toEqual(['Connect your number', '/settings/integrations?connect=whatsapp'])

    // An agent without Settings access isn't sent to a page they can't open
    admin.yes = false
    const note = mountMessage(message).find('.delivery-note')
    admin.yes = true
    expect(note.findAll('a').map(a => a.text())).toEqual(['Open Meta test list'])
  })

  it('a lost connection offers only reconnecting: there is no guide to link', () => {
    const note = mountMessage({
      message_type: 'bot',
      attributes: {
        delivery_status: 'The user must be an administrator, editor, or moderator of the page',
        delivery_advice: {
          reason: "The Facebook account that connected this Page can't manage it anymore.",
          fix: 'Ask a Page admin to reconnect it in Settings, Integrations.',
          scope: 'number', code: '190', help_url: '',
          action_label: 'Reconnect', action_url: '/settings/integrations',
        },
      },
    }).find('.delivery-note')
    expect(note.findAllComponents(RouterLinkStub).map(l => [l.text(), l.props('to')])).toEqual([['Reconnect', '/settings/integrations']])
    expect(note.findAll('a').map(a => a.text())).toEqual(['Reconnect'])
  })

  it('a reply refused for its own reason has no account fix link', () => {
    const note = mountMessage({
      message_type: 'agent', user_id: 'me',
      attributes: { delivery_status: 'window_expired', delivery_advice: { reason: 'More than 24 hours have passed.', fix: 'Send a template.', scope: 'message', help_url: 'https://docs.example/fix' } },
    }).find('.delivery-note')
    expect(note.text()).toContain('More than 24 hours have passed. Send a template.')
    expect(note.findAll('a')).toHaveLength(0)
  })

  describe('editing your reply', () => {
    const mine = { message_type: 'agent', user_id: 'me', id: 5, message: 'Your refund is on its way' }

    it('offers Edit only when it may be edited, and says Edited once it was', () => {
      expect(mountMessage(mine, { editable: true, saveEdit: vi.fn() }).find('.edit-btn').text()).toBe('Edit')
      expect(mountMessage(mine, { editable: false, saveEdit: vi.fn() }).find('.edit-btn').exists()).toBe(false)
      expect(mountMessage({ ...mine, attributes: { edited_at: ago(1) } }).find('.edited').text()).toBe('Edited')
      expect(mountMessage(mine).find('.edited').exists()).toBe(false)
    })

    it('edits in place: Enter saves, Escape puts it back', async () => {
      const saveEdit = vi.fn().mockResolvedValue(undefined)
      const wrapper = mountMessage(mine, { editable: true, saveEdit })
      await wrapper.find('.edit-btn').trigger('click')
      const box = wrapper.find('textarea')
      expect(box.element.value).toBe('Your refund is on its way')
      expect(wrapper.find('.edit-btn').exists()).toBe(false)

      await box.trigger('keydown', { key: 'Escape' })
      expect(wrapper.find('textarea').exists()).toBe(false)
      expect(saveEdit).not.toHaveBeenCalled()

      await wrapper.find('.edit-btn').trigger('click')
      await wrapper.find('textarea').setValue('  Your refund reaches you in 3 days ')
      await wrapper.find('textarea').trigger('keydown', { key: 'Enter' })
      await flushPromises()
      expect(saveEdit).toHaveBeenCalledWith('Your refund reaches you in 3 days')
      expect(wrapper.find('textarea').exists()).toBe(false)
    })

    it('on a touch keyboard Enter breaks the line and Save saves', async () => {
      screen.touch = true
      try {
        const saveEdit = vi.fn().mockResolvedValue(undefined)
        const wrapper = mountMessage(mine, { editable: true, saveEdit })
        await wrapper.find('.edit-btn').trigger('click')
        await wrapper.find('textarea').setValue('Line one')
        await wrapper.find('textarea').trigger('keydown', { key: 'Enter' })
        expect(saveEdit).not.toHaveBeenCalled()
        await wrapper.find('form').trigger('submit')
        await flushPromises()
        expect(saveEdit).toHaveBeenCalledWith('Line one')
      } finally {
        screen.touch = false
      }
    })

    it('Shift+Enter breaks the line; unchanged text saves nothing; a refused save keeps the draft', async () => {
      const saveEdit = vi.fn().mockRejectedValue(new Error('502'))
      const wrapper = mountMessage(mine, { editable: true, saveEdit })
      await wrapper.find('.edit-btn').trigger('click')
      await wrapper.find('textarea').trigger('keydown', { key: 'Enter', shiftKey: true })
      expect(saveEdit).not.toHaveBeenCalled()

      await wrapper.find('form').trigger('submit')
      expect(saveEdit).not.toHaveBeenCalled()
      expect(wrapper.find('textarea').exists()).toBe(false)

      await wrapper.find('.edit-btn').trigger('click')
      await wrapper.find('textarea').setValue('Changed')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(saveEdit).toHaveBeenCalledTimes(1)
      expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('Changed')
    })
  })
})

describe('ActionMenu', () => {
  const items = [{ id: 'a', label: 'First' }, { id: 'b', label: 'Second', separated: true }, { id: 'c', label: 'Off', disabled: true }]
  const mountMenu = () => mount(ActionMenu, { props: { label: 'More actions', items }, slots: { default: '…' }, attachTo: document.body })

  beforeEach(() => { document.body.innerHTML = '' })

  it('opens with focus on the first item, moves with the arrows and skips disabled ones', async () => {
    const wrapper = mountMenu()
    await wrapper.find('button').trigger('click')
    await flushPromises()
    const menuItems = wrapper.findAll('[role="menuitem"]')
    expect(document.activeElement).toBe(menuItems[0].element)

    await wrapper.find('[role="menu"]').trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(menuItems[1].element)
    await wrapper.find('[role="menu"]').trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(menuItems[0].element)
    expect(wrapper.find('[role="separator"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('picks an item, closes and returns focus to the trigger', async () => {
    const wrapper = mountMenu()
    await wrapper.find('button').trigger('click')
    await flushPromises()
    await wrapper.findAll('[role="menuitem"]')[1].trigger('click')

    expect(wrapper.emitted('select')).toEqual([['b']])
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(document.activeElement).toBe(wrapper.find('button').element)
    wrapper.unmount()
  })

  it('closes on Escape', async () => {
    const wrapper = mountMenu()
    await wrapper.find('button').trigger('click')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(wrapper.find('button').attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })
})

describe('DetailsPanel', () => {
  const mountPanel = (fields: Partial<ChatDetail> = {}, props: Record<string, unknown> = {}) =>
    mount(DetailsPanel, { props: { chat: chat(fields), overlay: false, ...props } })

  beforeEach(() => {
    people.getPerson.mockReset()
    people.getPerson.mockResolvedValue({
      conversations: [
        { session_id: 's1', last_message: 'this one' },
        { session_id: 's0', last_message: 'Where is my parcel?', agent_name: 'Shop bot', status: 'closed', created_at: '2026-10-01T10:00:00Z' },
      ],
    })
  })

  it('shows the customer, their contact facts and the integrator fields', () => {
    const wrapper = mountPanel({ customer: { id: 'c1', email: 'maya@example.com', full_name: 'Maya', phone: '+49', meta_data: { student_name: 'Ana', empty: '' } } })
    expect(wrapper.find('.customer-name').text()).toBe('Maya')
    expect(wrapper.find('.customer-contact').text()).toBe('maya@example.com')
    const facts = wrapper.find('.customer .facts').findAll('.fact').map((f) => f.text())
    expect(facts).toEqual(['Phone+49', 'Student NameAna'])
  })

  it("lists the conversation's facts, and folds them away", async () => {
    const wrapper = mountPanel({ sentiment_label: 'negative' })
    const facts = () => wrapper.find('#details-conversation').findAll('.fact').map((f) => f.find('dt').text())
    expect(facts()).toEqual(['Status', 'AI agent', 'Channel', 'Handover', 'Sentiment', 'Started'])

    const toggle = wrapper.find('.section-toggle')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('#details-conversation').isVisible()).toBe(false)
  })

  it("leaves the customer's history and orders to the enterprise module", async () => {
    const wrapper = mountPanel()
    await flushPromises()

    expect(people.getPerson).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('Previous conversations')
    expect(wrapper.text()).not.toContain('Shopify orders')
  })

  it('says when the AI is paused, and when a chat was brought in from the phone', () => {
    const wrapper = mountPanel({ status: 'open', ai_paused_until: '9999-12-31T00:00:00Z', imported_at: NOW.toISOString() })
    expect(wrapper.text()).toContain('AI paused')
    expect(wrapper.text()).toContain('Imported')
  })

  it('has a close button only as a drawer', async () => {
    expect(mountPanel().find('[aria-label="Close details"]').exists()).toBe(false)
    const drawer = mountPanel({}, { overlay: true })
    await drawer.find('[aria-label="Close details"]').trigger('click')
    expect(drawer.emitted('close')).toHaveLength(1)
  })

  describe('Help center tab', () => {
    const HelpCenterPanel = defineComponent({ name: 'HelpCenterPanel', emits: ['inserted'], render: () => h('div', { class: 'hc' }, 'articles') })
    const mountTabbed = (overlay = false, helpCenter?: InboxHelpCenter) =>
      mount(DetailsPanel, {
        props: { chat: chat(), overlay },
        attachTo: document.body,
        global: {
          stubs: { HelpCenterPanel },
          provide: helpCenter ? { [INBOX_HELP_CENTER as symbol]: helpCenter } : {},
        },
      })
    const inbox = (): InboxHelpCenter => ({ reply: shallowRef(null), tab: ref('details'), focusRequested: ref(false), open: () => {} })
    const tabs = (wrapper: ReturnType<typeof mountTabbed>) =>
      wrapper.findAll('[role="tab"]').map((t) => `${t.text()}:${t.attributes('aria-selected')}:${t.attributes('tabindex')}`)

    beforeEach(() => { helpCenter.hasArticles = true })
    afterEach(() => { helpCenter.hasArticles = false })

    it('is not there without published articles: the panel is as it always was', () => {
      helpCenter.hasArticles = false
      const wrapper = mountTabbed()
      expect(wrapper.find('[role="tablist"]').exists()).toBe(false)
      expect(wrapper.find('[role="tabpanel"]').exists()).toBe(false)
      expect(wrapper.find('#details-conversation').isVisible()).toBe(true)
      expect(wrapper.findComponent(HelpCenterPanel).exists()).toBe(false)
      wrapper.unmount()
    })

    it('opens on Details, under the customer, and loads the articles only once its tab is chosen', async () => {
      const wrapper = mountTabbed()
      expect(wrapper.find('.customer + [role="tablist"]').exists()).toBe(true)
      expect(tabs(wrapper)).toEqual(['Details:true:0', 'Help center:false:-1'])
      const details = wrapper.find('#details-panel-details')
      expect(details.attributes('role')).toBe('tabpanel')
      expect(details.attributes('aria-labelledby')).toBe('details-tab-details')
      expect(details.find('#details-conversation').isVisible()).toBe(true)
      expect(wrapper.findComponent(HelpCenterPanel).exists()).toBe(false)

      await wrapper.find('#details-tab-help-center').trigger('click')
      expect(tabs(wrapper)).toEqual(['Details:false:-1', 'Help center:true:0'])
      expect(details.isVisible()).toBe(false)
      expect(wrapper.find('#details-panel-help-center').isVisible()).toBe(true)
      expect(wrapper.findComponent(HelpCenterPanel).exists()).toBe(true)
      wrapper.unmount()
    })

    it('moves between the tabs with the arrow keys, Home and End', async () => {
      const wrapper = mountTabbed()
      const list = wrapper.find('[role="tablist"]')
      await list.trigger('keydown', { key: 'ArrowRight' })
      await nextTick()
      expect(tabs(wrapper)[1]).toBe('Help center:true:0')
      expect(document.activeElement).toBe(wrapper.find('#details-tab-help-center').element)
      await list.trigger('keydown', { key: 'ArrowRight' })
      await nextTick()
      expect(tabs(wrapper)[0]).toBe('Details:true:0')
      await list.trigger('keydown', { key: 'End' })
      expect(tabs(wrapper)[1]).toBe('Help center:true:0')
      await list.trigger('keydown', { key: 'Home' })
      expect(tabs(wrapper)[0]).toBe('Details:true:0')
      await list.trigger('keydown', { key: 'ArrowLeft' })
      expect(tabs(wrapper)[1]).toBe('Help center:true:0')
      wrapper.unmount()
    })

    it('keeps the chosen tab from chat to chat, and in the next drawer', async () => {
      const shared = inbox()
      const first = mountTabbed(true, shared)
      await first.find('#details-tab-help-center').trigger('click')
      await first.setProps({ chat: chat({ session_id: 'other' }) })
      expect(tabs(first)[1]).toBe('Help center:true:0')
      first.unmount()
      const next = mountTabbed(true, shared)
      expect(tabs(next)[1]).toBe('Help center:true:0')
      expect(next.findComponent(HelpCenterPanel).exists()).toBe(true)
      next.unmount()
    })

    it('shows Details when a remembered Help center tab has no articles any more', () => {
      const shared = inbox()
      shared.tab.value = 'help-center'
      helpCenter.hasArticles = false
      const wrapper = mountTabbed(false, shared)
      expect(wrapper.find('#details-conversation').isVisible()).toBe(true)
      wrapper.unmount()
    })

    it('gets out of the way of the reply once an article goes in, as a drawer only', async () => {
      const shared = inbox()
      shared.tab.value = 'help-center'
      const inline = mountTabbed(false, shared)
      inline.findComponent(HelpCenterPanel).vm.$emit('inserted')
      expect(inline.emitted('close')).toBeUndefined()
      const drawer = mountTabbed(true, shared)
      drawer.findComponent(HelpCenterPanel).vm.$emit('inserted')
      expect(drawer.emitted('close')).toHaveLength(1)
      inline.unmount()
      drawer.unmount()
    })
  })
})

describe('ThreadComposer', () => {
  const mountComposer = (props: Record<string, unknown> = {}) =>
    mount(ThreadComposer, {
      props: {
        modelValue: '', mode: 'reply', canReply: true, canTakeOver: false, canSend: true, hasFiles: false,
        showTemplateNotice: false, teammates: [{ id: 'a', name: 'Asha Rao' }, { id: 't', name: 'Tom' }], ...props,
      },
      attachTo: document.body,
    })

  it('sends on Enter, breaks the line with Shift+Enter', async () => {
    const wrapper = mountComposer({ modelValue: 'Hi' })
    await wrapper.find('textarea').trigger('keydown', { key: 'Enter' })
    await wrapper.find('textarea').trigger('keydown', { key: 'Enter', shiftKey: true })
    expect(wrapper.emitted('send')).toHaveLength(1)
    wrapper.unmount()
  })

  it('on a touch keyboard Enter breaks the line and only the button sends', async () => {
    screen.touch = true
    try {
      const wrapper = mountComposer({ modelValue: 'Hi' })
      const enter = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true })
      wrapper.find('textarea').element.dispatchEvent(enter)
      expect(enter.defaultPrevented).toBe(false)
      expect(wrapper.emitted('send')).toBeUndefined()
      await wrapper.find('.send').trigger('click')
      expect(wrapper.emitted('send')).toHaveLength(1)
      wrapper.unmount()
    } finally {
      screen.touch = false
    }
  })

  it('tells the agent Shift+Enter breaks the line', () => {
    const wrapper = mountComposer()
    expect(wrapper.find('.newline-hint').text()).toBe('Shift ↵ new line')
    wrapper.unmount()
  })

  it('offers Send and close once there is something to send', async () => {
    expect(mountComposer().find('[aria-label="More send options"]').exists()).toBe(false)
    const wrapper = mountComposer({ modelValue: 'Done, refund sent.' })
    await wrapper.find('[aria-label="More send options"]').trigger('click')
    await wrapper.find('[role="menuitem"]').trigger('click')
    expect(wrapper.emitted('send-and-close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('keeps Send off when it may not send, and says when only a template reopens the chat', async () => {
    const wrapper = mountComposer({ modelValue: 'Hi', canSend: false, showTemplateNotice: true })
    expect(wrapper.find('.send').attributes('disabled')).toBeDefined()
    await wrapper.find('.window-closed .btn').trigger('click')
    expect(wrapper.emitted('send-template')).toHaveLength(1)
    wrapper.unmount()
  })

  it('offers a resize handle that steps with the arrow keys and remembers it for you', async () => {
    localStorage.clear()
    const wrapper = mountComposer()
    const handle = wrapper.find('[role="separator"]')
    expect(handle.attributes('aria-label')).toBe('Resize the message box')
    const before = Number(handle.attributes('aria-valuenow'))
    await handle.trigger('keydown', { key: 'ArrowUp' })
    expect(Number(handle.attributes('aria-valuenow'))).toBe(before + 16)
    expect(localStorage.getItem('cm-inbox-composer-height:me')).toBe(String(before + 16))
    await handle.trigger('keydown', { key: 'Home' })
    expect(localStorage.getItem('cm-inbox-composer-height:me')).toBeNull()
    wrapper.unmount()
  })

  it('has no resize handle on phones', () => {
    screen.mobile = true
    try {
      const wrapper = mountComposer()
      expect(wrapper.find('[role="separator"]').exists()).toBe(false)
      wrapper.unmount()
    } finally {
      screen.mobile = false
    }
  })
})

describe('ThreadComposer tools (#tools)', () => {
  const Tool = defineComponent({
    setup() {
      const handle = inject(COMPOSER_HANDLE)!
      handle.onKeydown((event) => {
        if (event.key !== 'Enter' || handle.text.value !== '/x') return false
        handle.text.value = 'Expanded reply'
        return true
      })
      return () => h('button', { class: 'tool', onClick: () => { handle.text.value = 'From a tool' } }, 'tool')
    },
  })
  const mountWithTool = (props: Record<string, unknown> = {}) =>
    mount(ThreadComposer, {
      props: {
        modelValue: '', mode: 'reply', canReply: true, canTakeOver: false, canSend: true, hasFiles: false,
        showTemplateNotice: false, teammates: [], 'onUpdate:modelValue': () => {}, ...props,
      },
      slots: { tools: () => h(Tool) },
    })

  it('lets a tool write the draft, and handle a key before the composer sends', async () => {
    const wrapper = mountWithTool({ modelValue: '/x' })
    await wrapper.find('textarea').trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['Expanded reply'])

    await wrapper.find('.tool').trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['From a tool'])
  })

  it('shows no reply tools while writing a note', () => {
    expect(mountWithTool({ mode: 'note' }).find('.tool').exists()).toBe(false)
  })

  it('offers the help center in a reply, not in a note', () => {
    helpCenter.hasArticles = true
    try {
      const button = '[aria-label="Find a help center article"]'
      const inInbox = (props: Record<string, unknown> = {}) =>
        mount(ThreadComposer, {
          props: {
            modelValue: '', mode: 'reply', canReply: true, canTakeOver: false, canSend: true, hasFiles: false,
            showTemplateNotice: false, teammates: [], ...props,
          },
          global: { provide: { [INBOX_HELP_CENTER as symbol]: { reply: shallowRef(null), tab: ref('details'), focusRequested: ref(false), open: () => {} } } },
        })
      expect(inInbox().find(button).exists()).toBe(true)
      expect(inInbox({ mode: 'note' }).find(button).exists()).toBe(false)
      // Outside the inbox there is no details panel to open
      expect(mountWithTool().find(button).exists()).toBe(false)
    } finally {
      helpCenter.hasArticles = false
    }
  })

  it('takes an article from the details panel into the reply, leaving a note for it', async () => {
    let target!: InboxHelpCenter
    const text = ref('Started a note')
    const mode = ref<'reply' | 'note'>('note')
    const canSend = ref(false)
    const Host = defineComponent({
      setup() {
        target = provideInboxHelpCenter(() => {})
        return () => h(ThreadComposer, {
          modelValue: text.value, 'onUpdate:modelValue': (v: string) => { text.value = v },
          mode: mode.value, 'onUpdate:mode': (v: 'reply' | 'note') => { mode.value = v },
          canReply: true, canTakeOver: false, canSend: canSend.value, hasFiles: false,
          showTemplateNotice: false, teammates: [],
        })
      },
    })
    const wrapper = mount(Host, { attachTo: document.body })
    const reply = target.reply.value!
    expect(reply.ready.value).toBe(false)
    canSend.value = true
    await nextTick()
    expect(reply.ready.value).toBe(true)
    await reply.insert('Open Billing.')
    expect(mode.value).toBe('reply')
    expect(text.value).toBe('Started a note\nOpen Billing.')
    wrapper.unmount()
    expect(target.reply.value).toBeNull()
  })
})

describe('ThreadComposer notes', () => {
  const mountComposer = (props: Record<string, unknown> = {}) =>
    mount(ThreadComposer, {
      props: {
        modelValue: '', mode: 'note', canReply: false, canTakeOver: true, canSend: false, hasFiles: false,
        showTemplateNotice: false, teammates: [{ id: 'a', name: 'Asha Rao' }, { id: 't', name: 'Tom' }], ...props,
      },
      attachTo: document.body,
    })

  it('adds a note with the teammates still mentioned in it', async () => {
    const wrapper = mountComposer({ modelValue: '' })
    const box = wrapper.find('textarea')
    await wrapper.setProps({ modelValue: 'Check this @As' })
    ;(box.element as HTMLTextAreaElement).setSelectionRange(14, 14)
    await box.trigger('input')
    expect(wrapper.findAll('[role="option"]').map((o) => o.text())).toEqual(['Asha Rao'])

    await box.trigger('keydown', { key: 'Enter' })
    const picked = wrapper.emitted('update:modelValue')!.at(-1)![0] as string
    expect(picked).toBe('Check this @Asha Rao ')

    await wrapper.setProps({ modelValue: picked + 'please' })
    await box.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send-note')).toEqual([['Check this @Asha Rao please', ['a']]])
    wrapper.unmount()
  })

  it("is amber and needs no takeover; Reply asks to take the chat over", async () => {
    const wrapper = mountComposer({ modelValue: 'x' })
    expect(wrapper.find('.composer').classes()).toContain('note')
    expect(wrapper.find('.send').text()).toBe('Add note')
    expect(wrapper.find('.send').attributes('disabled')).toBeUndefined()
    await wrapper.find('[role="tab"]').trigger('click')
    expect(wrapper.emitted('take-over')).toHaveLength(1)
    expect(wrapper.emitted('update:mode')).toBeUndefined()
    wrapper.unmount()
  })

  it('switches to Reply once the chat is yours, and Escape closes the mention list', async () => {
    const wrapper = mountComposer({ canReply: true, modelValue: '@' })
    const box = wrapper.find('textarea')
    ;(box.element as HTMLTextAreaElement).setSelectionRange(1, 1)
    await box.trigger('input')
    expect(wrapper.findAll('[role="option"]')).toHaveLength(2)
    await box.trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)

    await wrapper.find('[role="tab"]').trigger('click')
    expect(wrapper.emitted('update:mode')).toEqual([['reply']])
    wrapper.unmount()
  })
})

describe('ThreadNote', () => {
  const note = { id: 1, body: '@Tom the EU list is missing <b>here</b>', user_id: 'me', user_name: 'Sam', mentions: [{ user_id: 't', name: 'Tom' }], created_at: '2026-11-13T10:00:00Z' }

  it("is labelled private, says who wrote it, bolds mentions and never renders markup", () => {
    const wrapper = mount(ThreadNote, { props: { note, currentUserId: 'me' } })
    expect(wrapper.find('.label').text()).toBe('Note · only your team sees this')
    expect(wrapper.find('.meta').text()).toMatch(/^You · /)
    expect(wrapper.find('.mention').text()).toBe('@Tom')
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.find('.body').text()).toContain('<b>here</b>')
  })

  it("names the AI agent that wrote it, and a teammate who left as a teammate", () => {
    const byAgent = { ...note, user_id: null, user_name: null, agent_id: 'a1', agent_name: 'Shop bot', mentions: [] }
    expect(mount(ThreadNote, { props: { note: byAgent, currentUserId: 'me' } }).find('.meta').text()).toMatch(/^Shop bot \(AI\) · /)
    const gone = { ...note, user_id: null, user_name: null, mentions: [] }
    expect(mount(ThreadNote, { props: { note: gone, currentUserId: 'me' } }).find('.meta').text()).toMatch(/^A teammate · /)
  })
})

describe('useComposerDrafts', () => {
  it('keeps a note out of the reply when the mode flips under it', async () => {
    const mode = ref<'reply' | 'note'>('note')
    const reply = ref('')
    const session = ref('a')
    const { text, note } = useComposerDrafts(mode, reply, () => session.value)

    text.value = 'Customer is abusive, deny the refund'
    mode.value = 'reply' // taken over
    expect(text.value).toBe('')
    expect(reply.value).toBe('')

    text.value = 'Hi! Looking into it.'
    mode.value = 'note'
    expect(text.value).toBe('Customer is abusive, deny the refund')
    expect(reply.value).toBe('Hi! Looking into it.')

    session.value = 'b'
    await nextTick()
    expect(note.value).toBe('')
  })
})
