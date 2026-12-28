import { test, expect, createWidgetApp, findTickets, issueConversationToken, unique, AI_REPLY } from '@e2e'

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

// Typing a customer's email proves nothing, so only the team can say it is them.
test('an email that belongs to another customer is shown to the team, who can link them @tickets', async ({ agent, widget, llm, adminApi, ticketsPage }) => {
  const known = { name: unique('Mary'), email: `${unique('mary')}@example.com` }
  const { apiKey } = await createWidgetApp(adminApi, unique('acme-site'))
  await issueConversationToken(adminApi, apiKey, widget.widgetId, known)

  const summary = `Export never finishes ${unique('T')}`
  const report = { summary, description: summary, customer_email: known.email }
  await llm.script(agent, (s) => s.otherwise().callTool('create_ticket', report).thenReply('I have logged this for our team.'))
  await widget.embed()
  await widget.open()
  await widget.send(`My export never finishes. I am ${known.email}`)
  await expect(widget.lastAgentMessage()).toHaveText('I have logged this for our team.', AI_REPLY)

  await ticketsPage.goto()
  await ticketsPage.open(summary)
  await expect(ticketsPage.unconfirmedEmail).toContainText(known.email)
  await expect(ticketsPage.customer).not.toContainText(known.name)

  await ticketsPage.linkUnconfirmedEmail()
  await expect(ticketsPage.customer).toContainText(known.name)
  await expect(ticketsPage.customer).toContainText(known.email)
  await expect(ticketsPage.unconfirmedEmail).toBeHidden()
})
