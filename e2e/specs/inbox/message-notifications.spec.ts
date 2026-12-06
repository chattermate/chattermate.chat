import { test, expect, askForAPerson, setAiAnswers } from '@e2e'

// Issue #543: once you hold a chat, the customer's later replies (and a closed
// chat they reopen) reach you as notifications, not just as a quiet new line.

test.describe('notifications in a chat you hold', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test("the customer's reply to your question notifies you @inbox", async ({ agent, widget, inbox, llm }) => {
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.reply("What's your order number?")
    await expect(widget.lastAgentMessage()).toContainText("What's your order number?")

    await widget.send('It is 1234')

    await inbox.openNotificationsFromPeople('New message')
    await expect(inbox.notices.drawer).toContainText('New message')
    await expect(inbox.notices.drawer).toContainText(`${widget.customer.name} sent a new message.`)
  })

  test('a closed chat the customer reopens notifies you @inbox', async ({ agent, widget, inbox, llm }) => {
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.closeChat()
    await expect(widget.lastAgentMessage()).toContainText('Thank you for contacting us')

    await widget.send('Sorry, one more thing')

    await inbox.openNotificationsFromPeople('Chat reopened')
    await expect(inbox.notices.drawer).toContainText('Chat reopened')
    await expect(inbox.notices.drawer).toContainText(`${widget.customer.name} reopened a closed conversation.`)
  })

  test('with Let AI answer off, a chat the AI closed and the customer reopens notifies the team @inbox', async ({ agent, widget, inbox, llm, adminApi }) => {
    await llm.script(agent, (s) => s
      .when(/that is all/i).endChat('Glad I could help. Goodbye!')
      .otherwise().reply('Sure thing.'))
    await widget.embed()
    await widget.open()
    await widget.send('That is all, thanks')
    await expect(widget.lastAgentMessage()).toContainText('Glad I could help.')
    await setAiAnswers(adminApi, agent.id, false)

    await widget.send('Sorry, one more thing')

    await inbox.openNotificationsFromPeople('Chat reopened')
    await expect(inbox.notices.drawer).toContainText('Chat reopened')
  })

  test('with Let AI answer off, a new chat pages the team as waiting for a human @inbox', async ({ agent, widget, inbox, adminApi }) => {
    await setAiAnswers(adminApi, agent.id, false)
    await widget.embed()
    await widget.open()

    await widget.send('Is anyone there?')

    await inbox.openNotificationsFromPeople('Chat waiting for a human')
    await expect(inbox.notices.drawer).toContainText('Chat waiting for a human')
  })
})
