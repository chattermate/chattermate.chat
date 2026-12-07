import { test, expect, channels, expectUnchanged, orgName, unique, Mailbox, AI_REPLY, HANDOVER_NOTICE } from '@e2e'
import { env } from '@e2e/env'

test('an email reply stays in the customer\'s thread @channels', async ({ agent, llm, adminApi, request }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Happy to help with that.'))

  const chat = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith('Tess')
  await chat.send('Can I change my delivery address?')

  const mailbox = new Mailbox(request)
  await expect.poll(async () => (await mailbox.messagesTo(chat.address)).length, AI_REPLY).toBe(1)
  // One question, one model call, one email — a duplicate would arrive later.
  expect(await llm.requests(agent)).toHaveLength(1)
  await expectUnchanged('emails to the customer', async () => (await mailbox.messagesTo(chat.address)).length)
  const [reply] = await mailbox.messagesTo(chat.address)
  expect(reply.subject).toBe(`Re: ${chat.subject}`)
  // In-Reply-To is what makes mail clients file the answer under the question.
  expect((await mailbox.headers(reply.id))['In-Reply-To']).toEqual([chat.lastMessageId])
})

test('a customer\'s follow-up email continues the same conversation @channels', async ({ agent, llm, adminApi, request }) => {
  await llm.script(agent, (s) => s
    .when(/tuesday/i).reply('Tuesday works — I have noted it.')
    .otherwise().reply('Happy to help with that. Which day suits you?'))

  const chat = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith('Tess')
  await chat.send('Can I change my delivery day?')
  await expect.poll(() => chat.replies(), AI_REPLY).toHaveLength(1)
  await chat.send('Tuesday please')
  await expect.poll(() => chat.replies(), AI_REPLY).toEqual([
    'Happy to help with that. Which day suits you?',
    'Tuesday works — I have noted it.',
  ])

  // One conversation for this sender, holding both exchanges — not two.
  const conversations = await adminApi.get<Array<{ message_count: number }>>('/chats/recent', { params: { customer_email: chat.address } })
  expect(conversations).toHaveLength(1)
  expect(conversations[0].message_count).toBe(4)
})

test('an email reply still arrives, once, when the main mail relay refuses every message @channels', async ({ agent, llm, adminApi, request }) => {
  // .env.e2e makes the main relay a spent quota: it refuses each message and Mailpit is the fallback.
  await llm.script(agent, (s) => s.otherwise().reply('Happy to help with that.'))

  const relayAttempts = async () => (await (await request.get(`${env.fakeSmtpRelayUrl}/attempts`)).json()).attempts as number
  const attemptsBefore = await relayAttempts()
  const chat = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith('Tess')
  await chat.send('Can you confirm my order?')

  const mailbox = new Mailbox(request)
  await expect.poll(async () => (await mailbox.messagesTo(chat.address)).length, AI_REPLY).toBe(1)
  await expectUnchanged('emails to the customer', async () => (await mailbox.messagesTo(chat.address)).length)
  expect(await relayAttempts(), 'this email asked the main relay first, and was refused').toBeGreaterThan(attemptsBefore)
})

// Each email thread (a sender and a subject, Re:/Fwd: aside) is its own
// conversation, titled with the subject, the way the team knows it.
test('each subject is its own conversation, titled with it, and a reply stays in its thread @channels', async ({ agent, llm, adminApi, request, adminInbox }) => {
  await llm.script(agent, (s) => s
    .when(/logo/i).reply('Yes: Settings, then Branding.')
    .when(/currency/i).reply('Yes, per customer, under Billing.')
    .otherwise().reply('Open Invoices and press New.'))

  const customer = unique('Tess')
  const invoices = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    .newThread('How do I send my first invoice?')
  await invoices.send('How do I send my first invoice?')
  await expect.poll(() => invoices.replies(), AI_REPLY).toEqual(['Open Invoices and press New.'])
  // The customer answers the reply ("Re: …"), and later writes about something else
  await invoices.send('Thanks. Can I add my logo too?')
  await expect.poll(() => invoices.replies(), AI_REPLY).toEqual(['Open Invoices and press New.', 'Yes: Settings, then Branding.'])
  const currency = invoices.newThread('Can I change my invoice currency?')
  await currency.send('Can I change my invoice currency?')
  await expect.poll(() => currency.replies(), AI_REPLY).toEqual(['Yes, per customer, under Billing.'])
  await expectUnchanged('replies in the first thread', () => invoices.replies())

  // Mail clients file each answer under its own thread: the reply points at the
  // customer's latest email and keeps the thread's root in References
  const mailbox = new Mailbox(request)
  const [, logoAnswer] = await invoices.replyEmails()
  expect(await mailbox.header(logoAnswer.id, 'In-Reply-To')).toBe(invoices.lastMessageId)
  const references = await mailbox.header(logoAnswer.id, 'References')
  expect(references).toContain(invoices.firstMessageId)
  expect(references).toContain(invoices.lastMessageId)
  const [currencyAnswer] = await currency.replyEmails()
  expect(await mailbox.header(currencyAnswer.id, 'References')).toBe(currency.lastMessageId)

  // Two conversations for the team, one per thread, each holding its own emails
  await adminInbox.goto()
  await adminInbox.openConversationAbout(customer, 'How do I send my first invoice?')
  await expect(adminInbox.conversation(customer)).toHaveCount(2)
  await expect(adminInbox.lastCustomerMessage()).toContainText('Can I add my logo too?')
  await adminInbox.openConversationAbout(customer, 'Can I change my invoice currency?')
  await expect(adminInbox.lastCustomerMessage()).toContainText('Can I change my invoice currency?')
  await expect(adminInbox.customerMessage('How do I send my first invoice?')).toHaveCount(0)
  expect(await llm.requests(agent)).toHaveLength(3)
})

test.describe('a teammate on an email thread', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('a teammate\'s reply reaches the customer in their thread @channels @handover', async ({ agent, llm, adminApi, request, inbox }) => {
    await llm.script(agent, (s) => s
      .when(/person/i).handOver('Let me get a teammate.')
      .otherwise().reply('Happy to help!'))

    const customer = unique('Wanda')
    const chat = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
      .newThread('Refund for order 1042')
    await chat.send('I would like a person to look at my refund')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Let me get a teammate.'])

    await inbox.goto()
    await inbox.openConversationAbout(customer, 'Refund for order 1042')
    await inbox.takeOver()
    await inbox.reply('Hi, this is Sam. I have refunded order 1042.')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual([
      'Let me get a teammate.',
      HANDOVER_NOTICE,
      'Hi, this is Sam. I have refunded order 1042.',
    ])

    // Same thread as the AI's answers: Re: the subject, pointing at the customer's email
    const mailbox = new Mailbox(request)
    const teammateReply = (await chat.replyEmails()).at(-1)!
    expect(teammateReply.subject).toBe('Re: Refund for order 1042')
    expect(await mailbox.header(teammateReply.id, 'In-Reply-To')).toBe(chat.lastMessageId)
  })
})

// An inbox connected without a name of its own is labelled by its address;
// replies then carry the business's name, not a bare no-reply address.
test('replies carry the business\'s name when the inbox has none of its own @channels', async ({ agent, llm, adminApi, request, org }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Happy to help with that.'))
  const chat = (await channels.Email({ api: adminApi, request, agentId: agent.id })).chatWith(unique('Tess'))
  await chat.send('Do you ship to Canada?')
  await expect.poll(() => chat.replies(), AI_REPLY).toHaveLength(1)
  const [reply] = await chat.replyEmails()
  expect(reply.fromName).toBe(await orgName(adminApi, org.orgId))
})
