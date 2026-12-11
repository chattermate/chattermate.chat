import { test, expect, findTickets, unique, AI_REPLY } from '@e2e'

// A ticket's number is easy to guess, so it alone must not tell a visitor anything.
test('asking about a ticket by number answers its own customer only @tickets', async ({ agent, widget, llm, adminApi, makeVisitor }) => {
  const summary = `Export never finishes ${unique('T')}`
  await llm.script(agent, (s) => s.otherwise().createTicket('I have logged this for our team.', summary))
  await widget.embed()
  await widget.open()
  await widget.send('My export never finishes')
  await expect(widget.lastAgentMessage()).toHaveText('I have logged this for our team.', AI_REPLY)
  const [{ display_number: number }] = await findTickets(adminApi, summary)

  const lookedUp = async () => (await llm.requests(agent)).flatMap((r) => r.toolResults).join('\n')
  await llm.script(agent, (s) => s.otherwise().callTool('get_ticket_status', { ticket_number: number }).thenReply('I looked that up.'))

  const stranger = await makeVisitor()
  await stranger.embed()
  await stranger.open()
  await stranger.send(`What is happening with ${number}?`)
  await expect(stranger.lastAgentMessage()).toHaveText('I looked that up.', AI_REPLY)
  expect(await lookedUp()).toContain('No such ticket')
  expect(await lookedUp()).not.toContain(summary)

  await widget.send(`What is happening with ${number}?`)
  await expect(widget.lastAgentMessage()).toHaveText('I looked that up.', AI_REPLY)
  expect(await lookedUp()).toContain(summary)
})
