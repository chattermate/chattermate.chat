import { test, expect, unique, askForAPerson } from '@e2e'

// A reply counts as sent only once the server has stored it (#614): one sent
// while the dashboard's live connection was down used to sit in the thread
// looking sent, and never reach the customer.

test.describe('replying to a customer', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('a reply without a live connection still reaches the customer @inbox', async ({ agent, widget, inbox, llm }) => {
    const REPLY = 'Your order ships tomorrow.'
    await askForAPerson(agent, widget, llm)
    await inbox.loseLiveConnection()
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()

    await inbox.reply(REPLY)

    // The customer got the reply
    await expect(widget.lastAgentMessage()).toContainText(REPLY)
    await expect(inbox.notSent(REPLY)).toHaveCount(0)
    await inbox.page.reload()
    await expect(inbox.agentMessage(REPLY)).toHaveCount(1)
  })

  test('a reply that never leaves says Not sent, stays, and Retry sends it @inbox', async ({ agent, widget, inbox, llm }) => {
    const REPLY = 'Let me check that for you.'
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.failNextReply()

    await inbox.reply(REPLY)

    await expect(inbox.notSent(REPLY)).toBeVisible()
    await expect(inbox.toast('Reply not sent')).toBeVisible()
    await expect(inbox.messageInput).toHaveValue('')
    await expect(widget.agentMessages.filter({ hasText: REPLY })).toHaveCount(0)

    await inbox.retryReply(REPLY)

    await expect(widget.lastAgentMessage()).toContainText(REPLY)
    await expect(widget.agentMessages.filter({ hasText: REPLY })).toHaveCount(1)
  })

  test('a reply whose answer is lost is sent once, even after Retry @inbox', async ({ agent, widget, inbox, llm }) => {
    const REPLY = 'Refund approved.'
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.loseNextReplyAnswer()

    await inbox.reply(REPLY)

    // It arrived, but the inbox can't know that
    await expect(inbox.notSent(REPLY)).toBeVisible()
    await expect(widget.lastAgentMessage()).toContainText(REPLY)

    await inbox.retryReply(REPLY)

    await expect(widget.agentMessages.filter({ hasText: REPLY })).toHaveCount(1)
    await inbox.page.reload()
    await expect(inbox.agentMessage(REPLY)).toHaveCount(1)
  })

  test('a file sent with a reply whose answer is lost reaches the customer once @inbox', async ({ agent, widget, inbox, llm }) => {
    const REPLY = 'Here is your invoice.'
    const file = { name: 'invoice.txt', mimeType: 'text/plain', content: `Invoice ${unique('INV')}` }
    await askForAPerson(agent, widget, llm)
    await inbox.goto('/conversations?view=waiting')
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    await inbox.loseNextReplyAnswer()

    await inbox.replyWithFile(file, REPLY)

    await expect(inbox.notSent(REPLY)).toBeVisible()
    await expect(widget.attachment(file.name)).toHaveCount(1)

    await inbox.retryReply(REPLY)

    // Retry found the stored reply: the file was not uploaded or sent again
    await expect(inbox.attachment(file.name)).toHaveCount(1)
    await expect(widget.attachment(file.name)).toHaveCount(1)
    await inbox.page.reload()
    await expect(inbox.attachment(file.name)).toHaveCount(1)
  })
})
