import { test, expect, channels, connectWhatsAppNumber, digits, listChannelAccounts, unique, FakeExternals, IntegrationsPage, AI_REPLY } from '@e2e'

// Marcos Antequera, 9 Dec 2026: he connected Meta's test number, and Meta
// refused every AI reply with 131030 because the customer wasn't on the
// number's allowed list. The inbox only said "Not delivered", so it looked
// like ChatterMate was broken. A refused reply now says why and what to do,
// and the number's card says it's a test number before anything fails.

const NOT_ALLOWED = { error: { message: '(#131030) Recipient phone number not in allowed list', type: 'OAuthException', code: 131030, fbtrace_id: 'e2e' } }

// Meta's fields on its test number (account_mode SANDBOX, a +1 555 number)
const testNumberFields = (phoneNumberId: string, name: string) => ({
  id: phoneNumberId, display_phone_number: '+1 555-179-0204', verified_name: name,
  code_verification_status: 'NOT_VERIFIED', quality_rating: 'UNKNOWN', account_mode: 'SANDBOX',
  name_status: 'AVAILABLE_WITHOUT_REVIEW',
  health_status: { can_send_message: 'AVAILABLE', entities: [] },
})

// VEUR, 7 Dec 2026: whoever connected the Facebook Page lost their role on it
const PAGE_ROLE_LOST = { error: {
  message: 'The user must be an administrator, editor, or moderator of the page in order to impersonate it. If the page business requires Two Factor Authentication, the user also needs to enable Two Factor Authentication.',
  type: 'OAuthException', code: 190, error_subcode: 492, fbtrace_id: 'e2e',
} }

// 21 Dec 2026: Meta refused a reply because another app on the Page had the chat.
// Its text came in Arabic, and the inbox said to reconnect, which changes nothing.
const OTHER_APP_HAS_CHAT = { error: {
  message: '(#10) لم يتم إرسال الرسالة. يتحكم تطبيق آخر في سلسلة الرسائل هذه.',
  type: 'OAuthException', code: 10, error_subcode: 2018300, fbtrace_id: 'e2e',
} }

test.describe('why a reply was not delivered', () => {
  test('an AI reply Meta refuses shows the reason and the fix in the open inbox @channels @inbox', async ({ agent, llm, adminApi, request, inbox }) => {
    await llm.script(agent, (s) => s
      .when(/refund/i).reply('Your refund is on its way.')
      .otherwise().reply('Hi! How can I help?'))
    const customer = unique('Marcos')
    const chat = (await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    await chat.send('Hello')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Hi! How can I help?'])

    await inbox.goto()
    await inbox.openConversationWith(customer)
    await expect(inbox.aiMessage('Hi! How can I help?')).toBeVisible()

    // The next reply is refused the way Meta refuses a test number's unlisted recipient
    const restore = await new FakeExternals(request).fail({
      provider: 'graph', action: 'messages', contains: 'Your refund is on its way', status: 400, body: NOT_ALLOWED,
    })
    await chat.send('Where is my refund?')

    // The open thread updates by itself: no reload
    const refused = inbox.aiMessage('Your refund is on its way.')
    await expect(refused).toContainText('Not delivered', AI_REPLY)
    const note = inbox.deliveryNote(refused)
    await expect(note).toContainText("This is a Meta test number, so it can't message your customers.")
    await expect(note).toContainText('Connect your own WhatsApp number')
    await expect(note.getByRole('link', { name: 'Open Meta test list' })).toHaveAttribute('href', 'https://developers.facebook.com/apps/')
    // An agent can't open Settings, so isn't offered the link there
    await expect(note.getByRole('link', { name: 'Connect your number' })).toHaveCount(0)
    await restore()
    expect(await chat.replies()).not.toContain('Your refund is on its way.')

    // And it stays after a reload
    await inbox.goto()
    // The strip calls it a test number, not blocked
    await expect(inbox.whatsAppBlockedStrip()).toContainText("Meta test numbers can't message your customers")
    await inbox.openConversationWith(customer)
    await expect(inbox.deliveryNote(inbox.aiMessage('Your refund is on its way.'))).toContainText('This is a Meta test number')
  })

  test('a reply refused for its own reason says that, and the fix is the template @channels @inbox', async ({ agent, llm, adminApi, request, inbox }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Thanks for waiting.'))
    const customer = unique('Ines')
    const chat = (await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    const restore = await new FakeExternals(request).fail({
      provider: 'graph', action: 'messages', contains: chat.waId, status: 400,
      body: { error: { message: 'Re-engagement message', type: 'OAuthException', code: 131047, fbtrace_id: 'e2e' } },
    })
    await chat.send('Any news?')

    await inbox.goto()
    await inbox.openConversationWith(customer)
    const note = inbox.deliveryNote(inbox.aiMessage('Thanks for waiting.'))
    await expect(note).toContainText('More than 24 hours have passed', AI_REPLY)
    await expect(note).toContainText('Send an approved template')
    // Not the number's fault: no account fix link
    await expect(note.getByRole('link', { name: 'How to fix' })).toHaveCount(0)
    await restore()
  })
})

test.describe('a Messenger Page nobody can manage anymore', () => {
  test('is flagged for reconnecting, and the reply says a Page admin must do it @channels @inbox', async ({ agent, llm, adminApi, request, inbox }) => {
    const reply = `We open at nine, ${unique('shop')}.`
    await llm.script(agent, (s) => s.otherwise().reply(reply))
    const customer = unique('Lucia')
    const chat = (await channels.Messenger({ api: adminApi, request, agentId: agent.id })).chatWith(customer, { profileName: customer })
    const restore = await new FakeExternals(request).fail({
      provider: 'graph', action: 'messages', contains: reply, status: 400, body: PAGE_ROLE_LOST,
    })
    await chat.send('When do you open?')

    await inbox.goto()
    await inbox.openConversationWith(customer)
    const refused = inbox.aiMessage(reply)
    await expect(refused).toContainText('Not delivered', AI_REPLY)
    const note = inbox.deliveryNote(refused)
    await expect(note).toContainText("The Facebook account that connected this Page can't manage it anymore.")
    await expect(note).toContainText('Ask a Page admin to reconnect it')
    await expect(note.getByRole('link')).toHaveCount(0) // no WhatsApp guide, and an agent can't open Settings

    const page = (await listChannelAccounts(adminApi)).find((a) => a.channel_type === 'messenger' && a.agent_id === agent.id)
    expect(page?.needs_reconnect).toBe(true)
    await restore()
  })
})

test.describe('a Messenger chat another app on the Page is handling', () => {
  test('the reply says so and links the Page setting, not reconnecting @channels @inbox', async ({ agent, llm, adminApi, request, inbox }) => {
    const reply = `We are open today, ${unique('clinic')}.`
    await llm.script(agent, (s) => s.otherwise().reply(reply))
    const customer = unique('Salma')
    const chat = (await channels.Messenger({ api: adminApi, request, agentId: agent.id })).chatWith(customer, { profileName: customer })
    const restore = await new FakeExternals(request).fail({
      provider: 'graph', action: 'messages', contains: reply, status: 400, body: OTHER_APP_HAS_CHAT,
    })
    await chat.send('Are you open?')

    await inbox.goto()
    await inbox.openConversationWith(customer)
    const refused = inbox.aiMessage(reply)
    await expect(refused).toContainText('Not delivered', AI_REPLY)
    const note = inbox.deliveryNote(refused)
    await expect(note).toContainText('Another app connected to your Page or Instagram account is handling this chat')
    await expect(note).not.toContainText('Reconnect')
    await expect(note.getByRole('link')).toHaveCount(1)
    await expect(note.getByRole('link', { name: 'Open Page settings' }))
      .toHaveAttribute('href', 'https://www.facebook.com/settings?tab=msgr_conversation_routing')
    await restore()
  })
})

test.describe('what a connected WhatsApp number can do', () => {
  test('Meta\'s test number says so on its card and in the numbers list @channels', async ({ adminApi, request, page }) => {
    const phoneNumberId = digits(15)
    const name = unique('Test Number')
    const restore = await new FakeExternals(request).respond({
      provider: 'graph', action: phoneNumberId, status: 200, body: testNumberFields(phoneNumberId, name),
    })
    const number = await connectWhatsAppNumber(adminApi, phoneNumberId)
    expect(number.account.number_status?.state).toBe('test')

    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.manage('WhatsApp')
    const label = number.account.display_name ?? ''
    await expect(integrations.whatsAppNumber(label)).toContainText("Test number: can't message your customers")
    await integrations.manageWhatsAppNumber(label)
    await expect(integrations.numberStatus()).toContainText('Test number: can only message up to 5 numbers you add in Meta')
    await expect(integrations.numberStatus()).toContainText('Connect your own WhatsApp number')
    await restore()
  })

  test('connecting your own number is one link away @channels', async ({ adminApi, page }) => {
    const number = await connectWhatsAppNumber(adminApi)
    const integrations = new IntegrationsPage(page)
    // Where the inbox's "Connect your number" goes
    await page.goto('/settings/integrations?connect=whatsapp')
    await expect(integrations.whatsAppNumber(number.account.display_name ?? '')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Add number' })).toBeVisible()
  })

  test('a live number says it is ready, with its daily limit @channels', async ({ adminApi, page }) => {
    // The fake answers a number's status with a 1K tier, as a live number has
    const number = await connectWhatsAppNumber(adminApi)
    expect(number.account.number_status?.state).toBe('ready')

    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.manage('WhatsApp')
    await integrations.manageWhatsAppNumber(number.account.display_name ?? '')
    await expect(integrations.numberStatus()).toContainText('Ready: can reply to customers')
    await expect(integrations.numberStatus()).toContainText('up to 1,000 customers a day')
  })
})
