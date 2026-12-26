import { test, expect, channels, chatsWithAgent, expectUnchanged, unique, AgentsPage, AI_REPLY } from '@e2e'

// A handed-over chat may wait a while: until someone takes it the AI goes on
// answering what it can, and the chat stays in the team's queue.

const ALREADY_WAITING = 'You have already handed this conversation to the team.'

test.describe('while a handover waits', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('the AI answers the next question, the chat stays in the queue, and the AI stops once a teammate takes it @handover', async ({ agent, widget, inbox, llm, adminApi }) => {
    await llm.script(agent, (s) => s
      .when(/human|person/i).handOver('Let me connect you with a teammate.')
      .when(/open/i).reply('We open at 9.')
      .otherwise().reply('Happy to help!'))
    await widget.embed()
    await widget.open()
    await widget.send('I want to talk to a person')
    await widget.shareContactDetails()

    await widget.send('When do you open?')
    await expect(widget.lastAgentMessage()).toHaveText('We open at 9.', AI_REPLY)
    expect((await chatsWithAgent(adminApi, agent.id))[0]).toMatchObject({ status: 'transferred', user_id: null })
    expect(JSON.stringify((await llm.requests(agent)).at(-1))).toContain(ALREADY_WAITING)

    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await widget.send('When do you open on Sunday?')
    await expect(inbox.lastCustomerMessage()).toContainText('When do you open on Sunday?')
    await expectUnchanged('model calls after takeover', async () => (await llm.requests(agent)).length)
  })
})

test('an agent with no team hands over too: the chat waits for everyone who can answer it, and the settings name them @handover', async ({ makeAgent, llm, adminApi, request, page }) => {
  const agent = await makeAgent({ transferToHuman: true })
  await llm.script(agent, (s) => s
    .when(/person/i).handOver('Our team will reply here.')
    .otherwise().reply('We open at 9.'))

  const chat = (await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })).chatWith(unique('Nora'))
  await chat.send('I want to talk to a person')
  await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Our team will reply here.'])
  expect((await chatsWithAgent(adminApi, agent.id))[0]).toMatchObject({ status: 'transferred', group_id: null, user_id: null })

  await chat.send('When do you open?')
  await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Our team will reply here.', 'We open at 9.'])

  const agents = new AgentsPage(page)
  await agents.openAgent(agent.id)
  await expect(agents.handoverFallback).toContainText('No group chosen, so ')
})
