import { test, expect, askForAPerson } from '@e2e'

// Closing is reported only once the server has stored it (#614): a close that
// never arrived used to say "Chat ended successfully" and come back open.

const CLOSING = 'Thank you for contacting us'

test.describe('closing a chat', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('a close without a live connection still closes, for good @inbox', async ({ agent, widget, inbox, llm }) => {
    await askForAPerson(agent, widget, llm)
    await inbox.loseLiveConnection()
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()

    await inbox.closeChat()

    // The close reached the server: the customer has the closing message
    await expect(widget.lastAgentMessage()).toContainText(CLOSING)
    await expect(inbox.banner).toContainText('This conversation is closed')
    await expect(inbox.toast('Chat closed')).toBeVisible()
    await inbox.page.reload()
    await inbox.openViewFor('Closed', widget.customer.name)
    await expect(inbox.conversation(widget.customer.name)).toBeVisible()
    await inbox.conversation(widget.customer.name).click()
    await expect(inbox.systemLine(CLOSING)).toHaveCount(1)
  })

  test('a close that fails says the chat is still open, and trying again closes it once @inbox', async ({ agent, widget, inbox, llm }) => {
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.failNextClose()

    await inbox.closeChat()

    await expect(inbox.toast('The chat is still open')).toBeVisible()
    await expect(inbox.banner).not.toContainText('This conversation is closed')
    await expect(inbox.messageInput).toBeEditable()
    await expect(inbox.systemLine(CLOSING)).toHaveCount(0)

    await inbox.closeChat()

    await expect(inbox.banner).toContainText('This conversation is closed')
    await expect(widget.lastAgentMessage()).toContainText(CLOSING)
    await inbox.page.reload()
    await expect(inbox.systemLine(CLOSING)).toHaveCount(1)
  })
})
