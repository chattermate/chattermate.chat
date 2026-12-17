import {
  test, expect, askForAPerson, createArticle, enableHelpCenter, setArticleStatus, unique, unpublishHelpCenter,
} from '@e2e'

// An agent replying in the inbox finds a help center article from the reply box
// and adds it to the reply. While the help center is public the customer gets
// the article's link; while it is kept for the team they get the answer as text,
// since the link would not open for them. Publishing is org-wide, so this runs
// in the serial `org` project.

test.use({ agentSettings: { transferToHuman: true } })

async function publishArticle(adminApi: Parameters<typeof createArticle>[0], question: string, answer: string) {
  const article = await createArticle(adminApi, { question, answer })
  return setArticleStatus(adminApi, article.id, 'published')
}

test('an agent adds a team-only article to a reply as plain text, by keyboard @help-center @inbox', async ({ adminApi, agent, widget, inbox, llm }) => {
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
  await expect(inbox.articlePickerHint).toHaveText('Adds the answer as text. Your help center is team-only.')
  await inbox.addHighlightedArticle(question)
  await expect(inbox.messageInput).toHaveValue(
    `Hold the reset button for ten seconds.\n\n- Unplug the router\n- Wait for ${code}\n\nSee our guide (https://example.com/guide).`)
  await expect(inbox.messageInput).toBeFocused()

  await inbox.sendTyped()
  await expect(widget.lastAgentMessage()).toContainText('Hold the reset button for ten seconds.')
  await expect(widget.lastAgentMessage()).toContainText(`Wait for ${code}`)
})

test('an agent adds a public article to a reply as its title and link @help-center @inbox', async ({ adminApi, agent, widget, inbox, llm }) => {
  const site = await enableHelpCenter(adminApi)
  const code = unique('HCP')
  const question = `Where are my invoices ${code}?`
  const article = await publishArticle(adminApi, question, 'Open **Billing** and pick a month.')

  await askForAPerson(agent, widget, llm)
  await inbox.goto('/conversations?view=waiting')
  await inbox.openConversationWith(widget.customer.name)
  await inbox.takeOver()

  await inbox.messageInput.fill('Here you go:')
  await inbox.searchHelpCenter(code)
  await expect(inbox.articlePickerHint).toHaveText('Adds the article’s link.')
  await inbox.addArticle(question)
  const link = `${site}/a/${article.slug}`
  await expect(inbox.messageInput).toHaveValue(`Here you go:\n${question}\n${link}`)

  await inbox.sendTyped()
  await expect(widget.lastAgentMessage()).toContainText(question)
  await expect(widget.lastAgentMessage()).toContainText(link)
})
