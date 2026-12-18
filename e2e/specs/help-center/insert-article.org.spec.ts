import {
  test, expect, askForAPerson, createArticle, enableHelpCenter, setArticleStatus, unique, unpublishHelpCenter,
} from '@e2e'

// An agent replying in the inbox opens the details panel's Help center tab,
// reads an article in full, and adds it to the reply to edit before sending.
// While the help center is kept for the team they add the answer as text, and
// there is no link to add, since it would not open for the customer; while it
// is public they may add the article's link. Publishing is org-wide, so this
// runs in the serial `org` project.

test.use({ agentSettings: { transferToHuman: true } })

async function publishArticle(adminApi: Parameters<typeof createArticle>[0], question: string, answer: string) {
  const article = await createArticle(adminApi, { question, answer })
  return setArticleStatus(adminApi, article.id, 'published')
}

test('an agent reads a team-only article in the details panel and adds it to a reply as plain text @help-center @inbox', async ({ adminApi, agent, widget, inbox, llm }) => {
  await unpublishHelpCenter(adminApi)
  const code = unique('HCI')
  const question = `How do I restart my router ${code}?`
  await publishArticle(adminApi, question,
    `Hold the **reset** button for ten seconds.\n\n- Unplug the router\n- Wait for ${code}\n\nSee [our guide](https://example.com/guide).`)

  await askForAPerson(agent, widget, llm)
  await inbox.goto('/conversations?view=waiting')
  await inbox.openConversationWith(widget.customer.name)
  await inbox.takeOver()

  await inbox.searchHelpCenter(code)
  await inbox.readTopArticleByKeyboard(question)
  await expect(inbox.helpCenter).toContainText(`Wait for ${code}`)
  await expect(inbox.helpCenterAction('Add link')).toHaveCount(0)
  // Reading adds nothing until asked
  await expect(inbox.messageInput).toHaveValue('')

  await inbox.addArticleToReply('Add to reply')
  await expect(inbox.messageInput).toHaveValue(
    `Hold the reset button for ten seconds.\n\n- Unplug the router\n- Wait for ${code}\n\nSee our guide (https://example.com/guide).`)

  await inbox.sendTyped()
  await expect(widget.lastAgentMessage()).toContainText('Hold the reset button for ten seconds.')
  await expect(widget.lastAgentMessage()).toContainText(`Wait for ${code}`)
})

test('an agent opens the Help center tab and adds a public article to a reply as its title and link @help-center @inbox', async ({ adminApi, agent, widget, inbox, llm }) => {
  const site = await enableHelpCenter(adminApi)
  const code = unique('HCP')
  const question = `Where are my invoices ${code}?`
  const article = await publishArticle(adminApi, question, 'Open **Billing** and pick a month.')

  await askForAPerson(agent, widget, llm)
  await inbox.goto('/conversations?view=waiting')
  await inbox.openConversationWith(widget.customer.name)
  await inbox.takeOver()

  await inbox.messageInput.fill('Here you go:')
  await inbox.searchHelpCenterTab(code)
  await inbox.readArticle(question)
  await expect(inbox.helpCenter).toContainText('Open Billing and pick a month.')
  await inbox.addArticleToReply('Add link')
  const link = `${site}/a/${article.slug}`
  await expect(inbox.messageInput).toHaveValue(`Here you go:\n${question}\n${link}`)

  await inbox.sendTyped()
  await expect(widget.lastAgentMessage()).toContainText(question)
  await expect(widget.lastAgentMessage()).toContainText(link)
})
