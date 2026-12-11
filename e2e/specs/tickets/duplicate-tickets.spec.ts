import { test, expect, customizeAgent, findTickets, unique, AI_REPLY } from '@e2e'

// The visitor ends their chat and starts another, then writes about the same thing.
test.describe('a new chat about something already reported', () => {
  test.beforeEach(async ({ agent, adminApi }) => {
    await customizeAgent(adminApi, agent.id, { allow_new_chat: true })
  })

  test('adds to the open ticket, which then answers in the new chat @tickets', async ({ agent, widget, llm, ticketsPage, adminApi }) => {
    const summary = `Export never finishes ${unique('T')}`
    await llm.script(agent, (s) => s.otherwise().createTicket('I have logged this for our team.', summary))
    await widget.embed()
    await widget.open()
    await widget.send('My export never finishes')
    await expect(widget.lastAgentMessage()).toHaveText('I have logged this for our team.', AI_REPLY)
    const [{ id, display_number: number }] = await findTickets(adminApi, summary)

    // The AI goes straight to a new ticket; told of the open one, it says it is the same issue
    const report = { summary, description: 'It now stops at 80 percent.' }
    await llm.script(agent, (s) => s.otherwise().callTools([
      { name: 'create_ticket', arguments: report },
      { name: 'create_ticket', arguments: { ...report, same_issue_as: number } },
    ]).thenReply('I added this to your existing ticket.'))
    await widget.startNewChat()
    await widget.send('The export still fails, it now stops at 80 percent')
    await expect(widget.lastAgentMessage()).toHaveText('I added this to your existing ticket.', AI_REPLY)

    const told = (await llm.requests(agent)).flatMap((r) => r.toolResults).join('\n')
    expect(told).toContain('already has unresolved tickets')
    await ticketsPage.goto()
    await expect(ticketsPage.row(summary)).toHaveCount(1)
    await ticketsPage.open(summary)
    await expect(ticketsPage.activity).toContainText('It now stops at 80 percent.')

    await adminApi.post(`/tickets/${id}/resolve`, { data: { outcome: 'fixed', customer_message: 'Your export is ready.' } })
    await expect(widget.lastAgentMessage()).toContainText('Your export is ready.', AI_REPLY)
  })

  test('opens another ticket when it is a different issue @tickets', async ({ agent, widget, llm, ticketsPage }) => {
    const id = unique('T')
    await llm.script(agent, (s) => s.otherwise().createTicket('I have logged this for our team.', `Export never finishes ${id}`))
    await widget.embed()
    await widget.open()
    await widget.send('My export never finishes')
    await expect(widget.lastAgentMessage()).toHaveText('I have logged this for our team.', AI_REPLY)

    const report = { summary: `Wrong VAT on invoice ${id}`, description: 'It charges 25 percent.', same_issue_as: 'new' }
    await llm.script(agent, (s) => s.otherwise().callTool('create_ticket', report).thenReply('I opened a ticket for the invoice.'))
    await widget.startNewChat()
    await widget.send('Also, my invoice has the wrong VAT')
    await expect(widget.lastAgentMessage()).toHaveText('I opened a ticket for the invoice.', AI_REPLY)

    await ticketsPage.goto()
    await expect(ticketsPage.row(id)).toHaveCount(2)
  })
})
