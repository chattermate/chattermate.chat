import { test, expect, chatsWithAgent, expectUnchanged, threadedSlackWorkspace, SlackThreadedDm, unique, AI_REPLY } from '@e2e'

// Slack used for internal support: one person raises unrelated requests from the
// same DM over time. With "Thread each direct message" on, each top-level DM is
// its own conversation, answered in its own thread, and that request's ticket
// updates land there too, not in the middle of the next request.
const HINT = '_Reply in this thread to continue this request._'

test('a Slack workspace that threads DMs keeps each request and its ticket updates in their own thread @channels', async ({ agent, llm, adminApi, request, ticketsPage }) => {
  const summary = `VPN disconnects every 10 minutes ${unique('T')}`
  await llm.script(agent, (s) => s
    .when(/VPN/i).createTicket('I have logged this for our IT team.', summary)
    .when(/monitor/i).reply('You can order one from the IT portal.')
    .otherwise().reply('Thanks, I have added that to your request.'))

  const workspace = await threadedSlackWorkspace({ api: adminApi, request, agentId: agent.id })
  const dm = new SlackThreadedDm(request, workspace, 'Riley')

  // The first request opens its own thread: the hint, then the answer.
  const vpn = await dm.ask('My VPN disconnects every 10 minutes')
  await expect.poll(() => dm.thread(vpn), AI_REPLY).toEqual([HINT, 'I have logged this for our IT team.'])

  // A reply in the thread continues that request, with no second hint.
  await dm.replyIn(vpn, 'It happens on the office wifi too')
  await expect.poll(() => dm.thread(vpn), AI_REPLY)
    .toEqual([HINT, 'I have logged this for our IT team.', 'Thanks, I have added that to your request.'])

  // An unrelated top-level DM is a separate request in a thread of its own.
  const monitor = await dm.ask('How do I order a new monitor?')
  await expect.poll(() => dm.thread(monitor), AI_REPLY).toEqual([HINT, 'You can order one from the IT portal.'])
  expect(await chatsWithAgent(adminApi, agent.id)).toHaveLength(2)

  // Resolving the VPN ticket tells the customer in the VPN thread only.
  await ticketsPage.goto()
  await ticketsPage.open(summary)
  const ticketId = new URL(ticketsPage.page.url()).pathname.split('/').at(-1)
  await adminApi.post(`/tickets/${ticketId}/resolve`, {
    data: { outcome: 'fixed', resolution_summary: 'Wifi profile fixed', customer_message: 'Good news: your VPN fix is live.' },
  })
  await expect.poll(async () => (await dm.thread(vpn)).at(-1), AI_REPLY).toContain('Good news: your VPN fix is live.')

  await expectUnchanged('the monitor thread', () => dm.thread(monitor))
  expect(await dm.thread(monitor)).toEqual([HINT, 'You can order one from the IT portal.'])
  expect(await dm.outsideThreads()).toEqual([])
})
