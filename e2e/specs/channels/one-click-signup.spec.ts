import {
  test, expect, accessExpired, connectWhatsAppNumber, cutOffMetaLogin, digits, isTouchScreen, listChannelAccounts,
  pickInMeta, IntegrationsPage, ON_A_PHONE, type ApiClient, type ChannelAccount,
} from '@e2e'

// One-click WhatsApp connect, through Meta's window (here the fake Facebook
// dialog in fake-externals). On a phone that window often can't get back to
// the dashboard that opened it: the browser reloads the dashboard while
// Facebook or the WhatsApp app is in front, or Facebook's page cuts the popup
// off from its opener. Then someone could finish Meta's signup on a phone
// again and again with nothing ever connected; these are those journeys.
//
// The code Meta hands back works once, and only with the callback it was
// issued for (the fake checks both), and the number is read from the signup
// itself: Meta's message naming it never reaches a page outside facebook.com.

/** The connect form for another number. The card already manages numbers
 *  (other tests share the org), so one is connected first. */
async function connectFormFor(adminApi: ApiClient, page: IntegrationsPage['page']): Promise<IntegrationsPage> {
  await connectWhatsAppNumber(adminApi)
  const integrations = new IntegrationsPage(page)
  await integrations.goto()
  await integrations.manage('WhatsApp')
  await integrations.addWhatsAppNumber()
  return integrations
}

/** The number the form says is connected: the workspace must have it. */
async function connectedNumber(integrations: IntegrationsPage, adminApi: ApiClient): Promise<{ name: string; names: string[] }> {
  const name = (await integrations.connectedWhatsAppNumber().textContent())?.replace(/\s*is connected\.\s*$/, '').trim() ?? ''
  const names = (await listChannelAccounts(adminApi)).map((account) => account.display_name ?? '')
  return { name, names }
}

/** The account as the workspace lists it now. */
async function listed(adminApi: ApiClient, account: ChannelAccount): Promise<ChannelAccount | undefined> {
  return (await listChannelAccounts(adminApi)).find((a) => a.id === account.id)
}

test.describe('one-click WhatsApp connect on a phone', () => {
  test.use(ON_A_PHONE)

  test('connects the number set up in Meta\'s window @channels', async ({ adminApi, page }) => {
    // The dashboard must take this for a phone, or these tests prove nothing about phones
    expect(await isTouchScreen(page)).toBe(true)
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('connects when Meta\'s window is cut off from the dashboard @channels', async ({ adminApi, page }) => {
    await cutOffMetaLogin(page.context())
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('connects through Back to ChatterMate when the phone dropped the dashboard\'s tab @channels', async ({ adminApi, page }) => {
    const integrations = await connectFormFor(adminApi, page)
    const popup = await integrations.signUpWithMeta()
    const meta = await popup.asOwnTab()
    await page.close()
    await meta.continue()
    // It can't close a tab it didn't open, so it shows the way back
    const back = new IntegrationsPage(await meta.goBackToChatterMate())
    // The dialog opens again by itself and finishes
    await expect(back.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(back, adminApi)
    expect(names).toContain(name)
  })

  test('connects when the phone reloaded the dashboard meanwhile @channels', async ({ adminApi, page }) => {
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await page.reload()
    await meta.continue()
    // The dialog opens again by itself and finishes
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })
})

test.describe('one-click WhatsApp connect without Meta\'s SDK', () => {
  // The suite blocks connect.facebook.net, as ad blockers do
  test('runs in Meta\'s window instead @channels', async ({ adminApi, page }) => {
    expect(await isTouchScreen(page)).toBe(false)
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })
})

test.describe('one-click WhatsApp reconnect on a phone', () => {
  test.use(ON_A_PHONE)

  test('a WhatsApp number whose access expired is reconnected, though the phone reloaded the dashboard meanwhile @channels', async ({ adminApi, page }) => {
    const number = await connectWhatsAppNumber(adminApi)
    accessExpired(number.account)
    const name = number.account.display_name ?? ''
    // In Meta's window the person picks the same number again
    await pickInMeta(page.context(), [number.phoneNumberId, digits(15)])

    const integrations = new IntegrationsPage(page)
    await integrations.goto()
    await integrations.manage('WhatsApp')
    await integrations.manageWhatsAppNumber(name, 'Reconnect')
    await integrations.reconnectInForm()
    const meta = await integrations.signUpWithMeta()
    await page.reload()
    await meta.continue()

    // The dialog opens again on that number by itself, and its access works again
    await expect(integrations.reconnectPrompt()).toHaveCount(0)
    await expect(integrations.connectedWhatsAppNumber()).toContainText(name)
    await expect.poll(async () => (await listed(adminApi, number.account))?.needs_reconnect).toBe(false)
  })
})

test.describe('one-click WhatsApp connect on a phone where Meta\'s window can\'t write down its result', () => {
  test.use(ON_A_PHONE)

  test('connects from the window\'s message when the dashboard can\'t write things down either @channels', async ({ adminApi, page }) => {
    // As a browser that blocks storage (only for the login's handoff, so the session stays signed in)
    await page.context().addInitScript(() => {
      const setItem = Storage.prototype.setItem
      Storage.prototype.setItem = function (key: string, value: string) {
        if (key.startsWith('cm.metaSignup')) throw new DOMException('The quota has been exceeded.', 'QuotaExceededError')
        return setItem.call(this, key, value)
      }
    })
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('connects from the window\'s message when its write lands where the dashboard can\'t read it @channels', async ({ adminApi, page }) => {
    // Storage works on the dashboard, but the window's write goes elsewhere (a partitioned or separate store)
    await page.context().addInitScript(() => {
      if (window.location.pathname !== '/meta-oauth-callback.html') return
      const setItem = Storage.prototype.setItem
      Storage.prototype.setItem = function (key: string, value: string) {
        if (key.startsWith('cm.metaSignup')) return undefined
        return setItem.call(this, key, value)
      }
    })
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })
})
