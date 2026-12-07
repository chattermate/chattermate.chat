import { test, expect, connectEmail, listChannelAccounts, unique, IntegrationsPage } from '@e2e'

// A workspace answers several support addresses: the Email card's Manage lists
// every inbox, adds another, opens one to change its settings (its address stays
// put: another address is another inbox) and disconnects just one.
//
// Other tests share the org and its Email card, so each test connects its own
// addresses and only ever touches those.

test.describe('email inboxes', () => {
  test('Manage lists every inbox and adds another @channels', async ({ adminApi, page }) => {
    const first = `${unique('support')}@e2e.example.com`
    const second = `${unique('sales')}@e2e.example.com`
    await connectEmail(adminApi, first)
    const integrations = new IntegrationsPage(page)
    await integrations.goto()

    await integrations.connectEmailInbox(second)
    await integrations.closeEmailDialog()
    await integrations.manage('Email')

    await expect(integrations.emailInbox(first)).toBeVisible()
    await expect(integrations.emailInbox(second)).toBeVisible()
    const addresses = (await listChannelAccounts(adminApi)).map((a) => a.external_account_id)
    expect(addresses).toEqual(expect.arrayContaining([first, second]))
  })

  test('an inbox keeps its address when its settings change @channels', async ({ adminApi, page }) => {
    const address = `${unique('help')}@e2e.example.com`
    await connectEmail(adminApi, address)
    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.manage('Email')

    // A new inbox waits for its first mail, so its row leads to setup
    await integrations.manageEmailInbox(address, 'Finish setup')
    await integrations.reconfigureEmail()

    await expect(integrations.emailAddressField()).toHaveValue(address)
    await expect(integrations.emailAddressField()).not.toBeEditable()
    await expect(integrations.emailDialog()).toContainText('To answer another address, add an inbox.')
  })

  test('disconnecting one inbox leaves the others connected @channels', async ({ adminApi, page }) => {
    const keep = `${unique('keep')}@e2e.example.com`
    const drop = `${unique('drop')}@e2e.example.com`
    await connectEmail(adminApi, keep)
    await connectEmail(adminApi, drop)
    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.manage('Email')

    await integrations.disconnectEmailInbox(drop)

    await expect(integrations.emailInbox(keep)).toBeVisible()
    const addresses = (await listChannelAccounts(adminApi)).map((a) => a.external_account_id)
    expect(addresses).toContain(keep)
    expect(addresses).not.toContain(drop)
  })
})
