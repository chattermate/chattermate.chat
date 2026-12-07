import {
  test, expect, connectEmail, emailStatus, expectUnchanged, forwardTestEmail, listChannelAccounts, routeToAgent, sendEmailTest, unique,
  IntegrationsPage,
} from '@e2e'

// Connecting a support inbox, and proving its mail reaches ChatterMate: the
// setup panel emails the support address a one-time test, and the inbox shows
// as receiving once that test comes back in. A community install has no
// forwarding addresses, so its mail comes in through the inbox's inbound-parse
// webhook (the enterprise suite covers forwarding addresses).
//
// Other tests share the org and its Email card, so each test connects its own
// address, and the card already holds an inbox (Manage, then Add inbox).

const TEST_LIMIT = 'Too many tests this hour. Try again later.'

async function inboxId(api: Parameters<typeof listChannelAccounts>[0], address: string): Promise<string> {
  const account = (await listChannelAccounts(api)).find((a) => a.external_account_id === address)
  if (!account) throw new Error(`no email inbox ${address}`)
  return String(account.id)
}

test.describe('a support inbox', () => {
  test.beforeEach(async ({ adminApi }) => {
    await connectEmail(adminApi, `${unique('existing')}@e2e.example.com`)
  })

  test('shows where its mail goes in, and the test email that comes back proves it, unanswered @channels', async ({ agent, llm, adminApi, request, page }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))
    const address = `${unique('help')}@e2e.example.com`
    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.connectEmailInbox(address)
    await routeToAgent(adminApi, await inboxId(adminApi, address), agent.id)

    await expect(integrations.emailState()).toHaveText('Not receiving email yet')
    await expect(integrations.emailWebhookUrl()).toHaveValue(/\/webhooks\/email\/[0-9a-f-]+\?token=.+/)
    await expect(integrations.emailSending()).toContainText('Replies are sent from')

    await integrations.sendEmailTest()
    await expect(integrations.toast(`Test email sent to ${address}`)).toBeVisible()
    await expect(integrations.emailState()).toHaveText('Waiting for the test email…')
    await expect(integrations.emailTestButton()).toBeDisabled()

    await forwardTestEmail(adminApi, request, address)
    // The panel looks every few seconds
    await expect(integrations.emailState()).toHaveText('Connected: receiving email', { timeout: 15_000 })
    await expect(integrations.emailTestButton()).toHaveText('Send another test')
    await expect(integrations.emailTestButton()).toBeEnabled()
    // Mail about the inbox itself is never answered as a customer's
    expect(await llm.requests(agent)).toHaveLength(0)
  })

  test('an earlier test email that comes back late proves nothing; the latest one does @channels', async ({ adminApi, request, page }) => {
    const address = `${unique('help')}@e2e.example.com`
    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.connectEmailInbox(address)
    const id = await inboxId(adminApi, address)

    // A test sent earlier (from the CLI, say), then another from the panel
    await sendEmailTest(adminApi, id)
    await integrations.sendEmailTest()
    await expect(integrations.emailState()).toHaveText('Waiting for the test email…')

    await forwardTestEmail(adminApi, request, address, { nth: 1 })
    await expectUnchanged('the inbox state', async () => (await emailStatus(adminApi, id)).state)
    await expect(integrations.emailState()).toHaveText('Waiting for the test email…')

    await forwardTestEmail(adminApi, request, address)
    await expect(integrations.emailState()).toHaveText('Connected: receiving email', { timeout: 15_000 })
  })

  test('a sixth test in an hour is refused, and the panel says so @channels', async ({ adminApi, page }) => {
    const address = `${unique('help')}@e2e.example.com`
    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.connectEmailInbox(address)
    const id = await inboxId(adminApi, address)
    for (let i = 0; i < 5; i++) await sendEmailTest(adminApi, id)

    await integrations.sendEmailTest()
    await expect(integrations.toast(TEST_LIMIT)).toBeVisible()
    await expect(integrations.emailState()).toHaveText('Not receiving email yet')
    await expect(integrations.emailTestButton()).toBeEnabled()
  })
})
