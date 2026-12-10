import {
  test, expect, channels, deliverWhatsAppReceipt, connectWhatsAppNumber, digits, expectUnchanged, listChannelAccounts, signUpWhatsAppNumber,
  unique, ApiClient, FakeExternals, IntegrationsPage, AI_REPLY,
} from '@e2e'

// A WhatsApp number can be connected and still unable to send: Meta refused to
// register it at signup, or its WhatsApp Business Account is blocked (a failed
// payment method locked tkt-8's account). Replies are accepted by the API and
// fail later, so without a warning the number looks healthy while every reply
// is lost.
//
// Other tests share the org and its WhatsApp card, so the card is checked for
// this test's number by name.

const PIN_MISMATCH = { error: { message: 'Two step verification PIN Mismatch', type: 'OAuthException', code: 133005, fbtrace_id: 'e2e' } }
const PAYMENT_BLOCKED = 'There is an error with the payment method. This will block business initiated conversations.'
const LOCKED = { code: 131031, title: 'Business account has been locked.' }
// DustAndFry and Deal By Deal, 2 Dec 2026: no card on the WhatsApp Business
// account (blocked) and an unverified business (only limited)
const NO_CARD_HEALTH = { health_status: {
  can_send_message: 'BLOCKED',
  entities: [
    { entity_type: 'WABA', can_send_message: 'BLOCKED', errors: [{ error_code: 141006, error_description: PAYMENT_BLOCKED }] },
    { entity_type: 'BUSINESS', can_send_message: 'LIMITED', errors: [{ error_code: 141010, error_description: 'Business not verified.' }] },
  ],
} }
// Receipts are applied in the background; one read a second is plenty
const FLAG_POLL = { ...AI_REPLY, intervals: [1_000] }

async function account(api: ApiClient, accountId: string) {
  return (await listChannelAccounts(api)).find((a) => a.id === accountId)
}

async function sendProblem(api: ApiClient, accountId: string): Promise<string | null> {
  return (await account(api, accountId))?.send_problem ?? null
}

/** Meta's error code the fix was chosen by */
async function sendProblemCode(api: ApiClient, accountId: string): Promise<string | null> {
  return (await account(api, accountId))?.send_problem_advice?.code ?? null
}

test.describe('a WhatsApp number Meta will not let send', () => {
  test('signup says why when Meta refuses to register it, and signing up again clears it @channels', async ({ adminApi, request, page }) => {
    const externals = new FakeExternals(request)
    const phoneNumberId = digits(15)
    const restore = await externals.fail({ provider: 'graph', action: 'register', contains: phoneNumberId, status: 400, body: PIN_MISMATCH })

    const number = await signUpWhatsAppNumber(adminApi, phoneNumberId)
    expect(number.account.send_problem).toBe('Two step verification PIN Mismatch')

    const integrations = new IntegrationsPage(page)
    const warning = integrations.cannotSendFor(number.account.display_name ?? '')
    await integrations.goto()
    await expect(integrations.card('WhatsApp')).toContainText(warning)
    // The numbers list flags it, and its Manage opens the reason
    await integrations.manage('WhatsApp')
    await expect(integrations.whatsAppNumber(number.account.display_name ?? '')).toContainText('Meta is blocking replies')
    await integrations.manageWhatsAppNumber(number.account.display_name ?? '')
    // Meta's code picks the fix: turn off two-step verification, then reconnect
    await expect(integrations.sendProblemGuide()).toContainText('Two-step verification')
    await expect(integrations.sendProblemGuide()).toContainText('Two step verification PIN Mismatch')
    await expect(integrations.sendProblemGuide().getByRole('button', { name: 'Reconnect' })).toBeVisible()

    // The customer turns off two-step verification in WhatsApp Manager and signs up again
    await restore()
    const again = await signUpWhatsAppNumber(adminApi, phoneNumberId)
    expect(again.account.id).toBe(number.account.id)
    expect(again.account.send_problem).toBeNull()

    await integrations.goto()
    await expect(integrations.card('WhatsApp')).not.toContainText(warning)
  })

  test('signup says why when Meta blocks the number\'s WhatsApp account @channels', async ({ adminApi, request, page }) => {
    const externals = new FakeExternals(request)
    const phoneNumberId = digits(15)
    // Registered fine, but the number's health says the WABA can't send (tkt-8)
    const restore = await externals.respond({ provider: 'graph', action: phoneNumberId, status: 200, body: NO_CARD_HEALTH })

    const number = await signUpWhatsAppNumber(adminApi, phoneNumberId)
    await restore()
    expect(number.account.send_problem).toBe(PAYMENT_BLOCKED)
    expect(number.account.send_problem_advice?.code).toBe('141006')

    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await expect(integrations.card('WhatsApp')).toContainText(integrations.cannotSendFor(number.account.display_name ?? ''))
    // The fix is a card in Meta, not a reconnect here
    await integrations.manage('WhatsApp')
    await integrations.manageWhatsAppNumber(number.account.display_name ?? '')
    const guide = integrations.sendProblemGuide()
    await expect(guide).toContainText('Under Payment methods, add a card.')
    await expect(guide).toContainText('only limits starting new chats')
    await expect(guide.getByRole('link', { name: 'Full guide' })).toHaveAttribute('href', /whatsapp-replies-not-delivered/)
    await expect(guide.getByRole('button', { name: 'Reconnect' })).toHaveCount(0)
  })

  test('a reply Meta blocks is marked in the inbox, which shows the fix above the list @channels @inbox', async ({ agent, llm, adminApi, request, inbox }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Your order ships tomorrow.'))
    const customer = unique('Priya')
    const chat = (await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    const externals = new FakeExternals(request)
    // Meta accepts the reply (its id is how the receipt finds it), then fails it
    const wamid = `wamid.${unique('blocked')}`
    const accept = await externals.respond({ provider: 'graph', action: 'messages', contains: chat.waId, status: 200,
      body: { messaging_product: 'whatsapp', messages: [{ id: wamid }] }, times: 1 })
    await chat.send('Where is my order?')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Your order ships tomorrow.'])
    await accept()

    // The receipt only says "locked"; the number's health check names the cause
    const health = await externals.respond({ provider: 'graph', action: chat.number.phoneNumberId, status: 200, body: NO_CARD_HEALTH })
    await deliverWhatsAppReceipt(request, chat.number, 'failed', [LOCKED], wamid)
    await expect.poll(() => sendProblemCode(adminApi, chat.number.account.id), FLAG_POLL).toBe('141006')
    await health()

    await inbox.goto()
    await expect(inbox.whatsAppBlockedStrip()).toContainText('Meta is blocking WhatsApp replies from')
    await expect(inbox.whatsAppBlockedStrip()).toContainText('not a ChatterMate issue')
    await inbox.openConversationWith(customer)
    const blockedReply = inbox.aiMessage('Your order ships tomorrow.')
    await expect(blockedReply).toContainText('Not delivered')
    // The reply says why, and that the fix is the number's
    await expect(inbox.deliveryNote(blockedReply)).toContainText('Meta has locked your WhatsApp Business account')
    await expect(inbox.deliveryNote(blockedReply).getByRole('link', { name: 'How to fix' })).toBeVisible()
    await inbox.openWhatsAppBlockedFix()
    await expect(inbox.whatsAppBlockedFix()).toContainText('Billing and payments')

    // Fixed in Meta: the next reply is delivered and the line goes
    await deliverWhatsAppReceipt(request, chat.number, 'delivered')
    await expect.poll(() => sendProblemCode(adminApi, chat.number.account.id), FLAG_POLL).toBeNull()
  })

  test('a reply Meta fails because the account is locked flags it, and a delivered one clears it @channels', async ({ adminApi, request, page }) => {
    const number = await connectWhatsAppNumber(adminApi)
    expect(number.account.send_problem).toBeNull()

    await deliverWhatsAppReceipt(request, number, 'failed', [LOCKED])
    await expect.poll(() => sendProblem(adminApi, number.account.id), FLAG_POLL).toBe('Business account has been locked.')

    const integrations = new IntegrationsPage(page)
    const warning = integrations.cannotSendFor(number.account.display_name ?? '')
    await integrations.goto()
    await expect(integrations.card('WhatsApp')).toContainText(warning)

    // The customer fixes it with Meta; the next reply is delivered
    await deliverWhatsAppReceipt(request, number, 'delivered')
    await expect.poll(() => sendProblem(adminApi, number.account.id), FLAG_POLL).toBeNull()
    await integrations.goto()
    await expect(integrations.card('WhatsApp')).not.toContainText(warning)
  })

  test('a reply that fails for its own reason does not flag the number @channels', async ({ adminApi, request }) => {
    const number = await connectWhatsAppNumber(adminApi)

    await deliverWhatsAppReceipt(request, number, 'failed', [{ code: 131047, title: 'Re-engagement message' }])

    await expectUnchanged('the number\'s send problem', () => sendProblem(adminApi, number.account.id))
    expect(await sendProblem(adminApi, number.account.id)).toBeNull()
  })
})
