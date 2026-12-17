import {
  test, expect, accessExpired, connectMessenger, cutOffMetaLogin, digits, listChannelAccounts, metaToken, pickInMeta,
  IntegrationsPage, ON_A_PHONE, type ApiClient, type ChannelAccount,
} from '@e2e'

// Reconnecting a Facebook Page with Messenger's one-click login, on a phone
// whose dashboard loses Meta's window on the way (see one-click-signup.spec.ts).
//
// The Messenger card manages one Page at a time, the oldest needing
// reconnecting, and other tests leave Pages that need it. So each test makes
// its own Page the oldest, which only holds while nothing else runs: hence
// the serial `org` project.

/** The account as the workspace lists it now. */
async function listed(adminApi: ApiClient, account: ChannelAccount): Promise<ChannelAccount | undefined> {
  return (await listChannelAccounts(adminApi)).find((a) => a.id === account.id)
}

test.describe('one-click Messenger reconnect on a phone', () => {
  test.use(ON_A_PHONE)

  test('a Facebook Page whose access expired is reconnected though Meta\'s window is cut off from the dashboard @channels', async ({ adminApi, page }) => {
    const pageId = digits(15)
    const messenger = await connectMessenger(adminApi, pageId, metaToken(pageId))
    // The card manages one Page at a time: the oldest needing reconnecting, so this one
    accessExpired(messenger, { first: true })
    await pickInMeta(page.context(), [pageId])
    await cutOffMetaLogin(page.context())

    const integrations = new IntegrationsPage(page)
    const form = integrations.messengerConnectForm()
    await integrations.goto()
    await integrations.manage('Messenger')
    await integrations.reconnectInForm(form)
    const meta = await integrations.signUpWithMeta(form)
    await meta.continue()

    await expect(integrations.reconnectPrompt()).toHaveCount(0)
    await expect(integrations.connectedAccount(form)).toContainText(messenger.display_name ?? '')
    await expect.poll(async () => (await listed(adminApi, messenger))?.needs_reconnect).toBe(false)
  })

  test('a Facebook Page is reconnected though the phone reloaded the dashboard meanwhile @channels', async ({ adminApi, page }) => {
    const pageId = digits(15)
    const messenger = await connectMessenger(adminApi, pageId, metaToken(pageId))
    accessExpired(messenger, { first: true })
    await pickInMeta(page.context(), [pageId])

    const integrations = new IntegrationsPage(page)
    const form = integrations.messengerConnectForm()
    await integrations.goto()
    await integrations.manage('Messenger')
    await integrations.reconnectInForm(form)
    const meta = await integrations.signUpWithMeta(form)
    await page.reload()
    await meta.continue()

    await expect(integrations.reconnectPrompt()).toHaveCount(0)
    await expect(integrations.connectedAccount(form)).toContainText(messenger.display_name ?? '')
    await expect.poll(async () => (await listed(adminApi, messenger))?.needs_reconnect).toBe(false)
  })
})
