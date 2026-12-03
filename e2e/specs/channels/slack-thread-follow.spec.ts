import {
  test, expect, chatsWithAgent, expectUnchanged, installSlackWorkspace, listChannelAccounts, routeToAgent, slackPerson, unique,
  FakeExternals, SlackChannelThread, AI_REPLY,
} from '@e2e'

// Slack used for internal support in a channel: someone asks in a thread, a
// colleague chimes in, someone mentions the bot. Once mentioned, the bot follows
// that thread: it knows what was said before it arrived, answers the person who
// asked without another @, and keeps everyone else's replies for the record
// (the inbox, and what the AI is told) without answering them.

test('the bot brought into a Slack thread knows the thread, follows it, and answers only the person who asked @channels', async ({ agent, llm, adminApi, request, adminInbox }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Thanks, looking into it.'))
  const workspace = await installSlackWorkspace(adminApi, request)
  await routeToAgent(adminApi, workspace.account.id, agent.id)
  const ada = await slackPerson(request, unique('Ada Lovelace'))
  const grace = await slackPerson(request, unique('Grace Hopper'))
  const thread = new SlackChannelThread(request, workspace)

  // The thread was under way before anyone mentioned the bot
  await thread.saidBefore([
    { by: grace, text: 'The VPN is down for the London office' },
    { by: ada, text: 'Same for me since 9am' },
  ])
  await thread.mention(ada, 'can you help?')
  // Slack sends a mention twice (app_mention and the channel message): answered once
  await expect.poll(() => thread.botReplies(), AI_REPLY).toEqual(['Thanks, looking into it.'])
  await expect.poll(async () => (await llm.requests(agent)).at(-1)?.system ?? '', AI_REPLY)
    .toContain(`- ${grace.name}: "The VPN is down for the London office"`)

  // The person who asked carries on without @
  await thread.reply(ada, 'It drops on the office wifi only')
  await expect.poll(async () => (await thread.botReplies()).length, AI_REPLY).toBe(2)

  // A colleague's reply is kept, not answered
  await thread.reply(grace, 'Restarting the router fixed it for me')
  await expectUnchanged('the bot\'s replies in the thread', () => thread.botReplies())
  expect(await thread.botReplies()).toHaveLength(2)

  // ...and the AI is told it on the next answer to the person who asked
  await thread.reply(ada, 'Should I restart mine?')
  await expect.poll(async () => (await thread.botReplies()).length, AI_REPLY).toBe(3)
  expect((await llm.requests(agent)).at(-1)?.system).toContain(`- ${grace.name}: "Restarting the router fixed it for me"`)
  expect(await chatsWithAgent(adminApi, agent.id)).toHaveLength(1)

  // The inbox shows the whole thread, each message under who wrote it
  await adminInbox.goto()
  await adminInbox.openConversationWith(ada.name)
  await expect(adminInbox.customerMessage('The VPN is down for the London office')).toContainText(`Earlier in the thread · ${grace.name}`)
  await expect(adminInbox.customerMessage('Same for me since 9am')).toContainText(`Earlier in the thread · ${ada.name}`)
  await expect(adminInbox.customerMessage('Restarting the router fixed it for me')).toContainText(`From ${grace.name}`)
  await expect(adminInbox.customerMessage('It drops on the office wifi only')).not.toContainText('From ')
})

test('a closed Slack thread reopens only for the person who asked, and the AI still knows the thread @channels', async ({ agent, llm, adminApi, request, adminInbox }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Thanks, looking into it.'))
  const workspace = await installSlackWorkspace(adminApi, request)
  await routeToAgent(adminApi, workspace.account.id, agent.id)
  const ada = await slackPerson(request, unique('Ada Lovelace'))
  const grace = await slackPerson(request, unique('Grace Hopper'))
  const thread = new SlackChannelThread(request, workspace)
  await thread.saidBefore([
    { by: grace, text: 'The VPN is down for the London office' },
    { by: ada, text: 'Same for me since 9am' },
  ])
  await thread.mention(ada, 'can you help?')
  await expect.poll(async () => (await thread.botReplies()).length, AI_REPLY).toBe(1)

  await adminInbox.goto()
  await adminInbox.openConversationWith(ada.name)
  await adminInbox.takeOver()
  await adminInbox.closeChat()
  await expect.poll(async () => (await thread.botReplies()).at(-1) ?? '').toContain('Thank you for contacting us')

  // A colleague's "thanks" afterwards stays in Slack
  await thread.reply(grace, 'Thanks all!')
  await expectUnchanged('the bot\'s replies in the thread', () => thread.botReplies())
  expect(await chatsWithAgent(adminApi, agent.id)).toHaveLength(1)

  // The person who asked reopens it, and the new chat starts with the thread
  await thread.reply(ada, 'It is down again')
  await expect.poll(async () => (await thread.botReplies()).at(-1), AI_REPLY).toBe('Thanks, looking into it.')
  expect(await chatsWithAgent(adminApi, agent.id)).toHaveLength(2)
  expect((await llm.requests(agent)).at(-1)?.system).toContain(`- ${grace.name}: "The VPN is down for the London office"`)
})

test('a Slack thread the bot was never mentioned in is not kept or answered @channels', async ({ agent, llm, adminApi, request }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Thanks, looking into it.'))
  const workspace = await installSlackWorkspace(adminApi, request)
  await routeToAgent(adminApi, workspace.account.id, agent.id)
  const ada = await slackPerson(request, unique('Ada Lovelace'))
  const thread = new SlackChannelThread(request, workspace)

  await thread.reply(ada, 'Lunch at 1?')
  await expectUnchanged('the bot\'s replies in the thread', () => thread.botReplies())
  expect(await thread.botReplies()).toEqual([])
  expect(await chatsWithAgent(adminApi, agent.id)).toEqual([])
})

test('a Slack workspace connected before threads were followed is asked to reconnect, and mentions are still answered @channels', async ({ agent, llm, adminApi, request }) => {
  await llm.script(agent, (s) => s.otherwise().reply('Thanks, looking into it.'))
  const workspace = await installSlackWorkspace(adminApi, request, { oldScopes: true })
  await routeToAgent(adminApi, workspace.account.id, agent.id)
  const account = (await listChannelAccounts(adminApi)).find((a) => a.id === workspace.account.id)
  expect(account?.permissions_outdated).toBe(true)

  // Without channels:history Slack refuses to read the thread
  const ada = await slackPerson(request, unique('Ada Lovelace'))
  const thread = new SlackChannelThread(request, workspace)
  await new FakeExternals(request).fail({ provider: 'slack', action: 'conversations.replies', contains: thread.ts, status: 200,
    body: { ok: false, error: 'missing_scope', needed: 'channels:history' } })
  await thread.mention(ada, 'is the VPN down?')
  await expect.poll(() => thread.botReplies(), AI_REPLY).toEqual(['Thanks, looking into it.'])
})

test('a Slack workspace installed now has every permission it needs @channels', async ({ adminApi, request }) => {
  const workspace = await installSlackWorkspace(adminApi, request)
  const account = (await listChannelAccounts(adminApi)).find((a) => a.id === workspace.account.id)
  expect(account?.permissions_outdated).toBe(false)
})
