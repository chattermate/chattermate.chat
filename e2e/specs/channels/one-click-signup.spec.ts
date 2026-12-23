import {
  test, expect, accessExpired, backFromAnotherApp, connectWhatsAppNumber, cutOffMetaLogin, digits, expectUnchanged, isTouchScreen, listChannelAccounts,
  pickInMeta, IntegrationsPage, LoginPage, MetaLoginWindow, ON_A_PHONE, swipeAway, type ApiClient, type ChannelAccount, type Member,
} from '@e2e'

/** How often the dashboard asks the server about a login (SERVER_POLL_MS in useSignupHandoff.ts). */
const DASHBOARD_POLL_MS = 3_000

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
    // Read before Meta's window takes the screen: only its last page's button sends it back
    await expect(integrations.signupSteps()).toContainText('tap "Continue to feature setup", not Back')
    await expect(integrations.signupSteps()).toContainText('Facebook opens WhatsApp Manager: come back to ChatterMate')
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('says to run it again when Meta\'s window closed with nothing sent back, and connects the second time @channels', async ({ adminApi, page }) => {
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.closeWithoutContinuing()
    await page.bringToFront()
    await expect(integrations.signupError()).toHaveText(
      'Facebook didn\'t send the connection back. Run it again and tap "Continue to feature setup" at the end.')
    // Nothing connected: the form is back at its start (other tests share the org's numbers)
    await expect(integrations.connectedWhatsAppNumber()).toHaveCount(0)

    const again = await integrations.signUpWithMeta()
    await expect(integrations.signupError()).toHaveCount(0)
    await again.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('connects when Meta\'s window is cut off from the dashboard @channels', async ({ adminApi, page }) => {
    await cutOffMetaLogin(page.context())
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    // While Meta's window is open the dialog says so, with the steps
    await expect(integrations.signupProgress()).toContainText('Waiting for Facebook')
    await expect(integrations.signupSteps()).toBeVisible()
    await meta.continue()
    // Cut off from the window: asking the server is how the dialog hears it connected
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
    // It is answered straight away: the default agent is on it, and the picker shows that one
    const account = (await listChannelAccounts(adminApi)).find((a) => a.display_name === name)
    expect(account?.agent_id).toBeTruthy()
    await expect(integrations.noAgentNotice()).toHaveCount(0)
    await expect(integrations.whatsAppConnectForm().getByLabel('AI agent')).toHaveValue(String(account?.agent_id))
    await expect(integrations.whatsAppConnectForm().getByRole('button', { name: 'Done' })).toBeVisible()
  })

  test('still connects, and says so, when the person went back from the connecting screen @channels', async ({ adminApi, page }) => {
    await cutOffMetaLogin(page.context())
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await integrations.backFromSignup()
    await expect(integrations.signupProgress()).toHaveCount(0)
    // Meta's window was finished after all: the dialog keeps asking the server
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
    // It can't close a tab it didn't open: it follows the server's finish, then shows the way back
    await expect(meta.callbackSays()).toContainText('WhatsApp connected')
    const callback = meta.page.url()
    const back = new IntegrationsPage(await meta.goBackToChatterMate())
    // The dialog opens again by itself, on the connected number
    await expect(back.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(back, adminApi)
    expect(names).toContain(name)

    // The callback opened again (a link scanner fetching it) changes nothing
    const replay = await back.page.context().newPage()
    await replay.goto(callback)
    await expect(new MetaLoginWindow(replay).callbackSays()).toContainText('WhatsApp connected')
    // Other tests add numbers to this workspace meanwhile: this one is there once
    const after = (await listChannelAccounts(adminApi)).filter((account) => account.display_name === name)
    expect(after).toHaveLength(1)
  })

  test('connects when the phone froze the dashboard in the background, with no reload @channels', async ({ adminApi, page }) => {
    await cutOffMetaLogin(page.context())
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    const state = new URL(meta.page.url()).searchParams.get('state')
    let reloaded = false
    page.on('load', () => { reloaded = true })
    // Facebook in front: the phone freezes the dashboard, timers and all
    const lifecycle = await page.context().newCDPSession(page)
    await lifecycle.send('Page.setWebLifecycleState', { state: 'frozen' })
    await meta.continue()
    await expect.poll(async () => (await adminApi.get<{ status: string }>(`/channels/meta/signups/${state}`)).status).toBe('connected')
    // Back in front: it hears at once, no reload
    await lifecycle.send('Page.setWebLifecycleState', { state: 'active' })
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    expect(reloaded).toBe(false)
  })

  test('offers the way back to finish again once the app is back, after it was swiped away @channels', async ({ adminApi, page }) => {
    // The server can't take this login on, so this browser must finish it
    await page.route('**/channels/meta/signups/*', (route) =>
      route.request().method() === 'POST' ? route.fulfill({ status: 503, body: '{}' }) : route.fallback())
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await page.goto('/conversations')
    await meta.continue()
    const offer = integrations.toast('Finish connecting WhatsApp')
    await expect(offer).toBeVisible()

    // Swiped away, it stays away while the person is here
    await swipeAway(page, offer)
    await expect(offer).toHaveCount(0)
    await expectUnchanged('the offer put away', () => offer.count(), DASHBOARD_POLL_MS * 2)

    // The phone was in another app and brings the dashboard back: offered again
    await backFromAnotherApp(page)
    await expect(offer).toBeVisible()
    await offer.getByRole('button', { name: 'Continue' }).click()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
  })

  test('says it connected on whichever dashboard page the person went to meanwhile @channels', async ({ adminApi, page }) => {
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await page.goto('/conversations')
    await meta.continue()
    await expect(page.getByText('WhatsApp connected')).toBeVisible()
    await expect(page).toHaveURL(/\/conversations/)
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

/** Sign up in Meta's window with the dashboard closed, then open it again. */
async function closedWhileInMeta(adminApi: ApiClient, page: IntegrationsPage['page']): Promise<IntegrationsPage> {
  const integrations = await connectFormFor(adminApi, page)
  const popup = await integrations.signUpWithMeta()
  const state = new URL(popup.page.url()).searchParams.get('state')
  // A tab of its own, as a phone hands Facebook one, so it outlives the dashboard
  const meta = await popup.asOwnTab()
  const context = page.context()
  await page.close()
  await meta.continue()
  // Connected by the server, with no dashboard open to do it
  await expect.poll(async () => (await adminApi.get<{ status: string }>(`/channels/meta/signups/${state}`)).status).toBe('connected')
  await meta.page.close()
  const again = new IntegrationsPage(await context.newPage())
  await again.goto()
  return again
}

/**
 * Signed in as an admin of their own, in a browser that blocks storage (only
 * for the login's handoff, so the session stays signed in). Such a page keeps
 * nothing and asks the server for this person's last login: another test's,
 * were they the suite's admin.
 */
async function signedInWithStorageBlocked(page: IntegrationsPage['page'], admin: Member): Promise<void> {
  await page.context().addInitScript(() => {
    const setItem = Storage.prototype.setItem
    Storage.prototype.setItem = function (key: string, value: string) {
      if (key.startsWith('cm.metaSignup')) throw new DOMException('The quota has been exceeded.', 'QuotaExceededError')
      return setItem.call(this, key, value)
    }
  })
  const login = new LoginPage(page)
  await login.goto()
  await login.signIn(admin.email, admin.password)
  await expect(page).not.toHaveURL(/\/login/)
}

test.describe('one-click WhatsApp connect on a phone, with the dashboard closed meanwhile', () => {
  test.use(ON_A_PHONE)

  test('connects though the dashboard was closed, and says so when it is opened again @channels', async ({ adminApi, page }) => {
    const again = await closedWhileInMeta(adminApi, page)
    // The dialog opens again by itself, on the connected number
    await expect(again.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(again, adminApi)
    expect(names).toContain(name)
  })
})

test.describe('one-click WhatsApp connect on a phone where the dashboard can\'t write things down', () => {
  test.use({ ...ON_A_PHONE, storageState: { cookies: [], origins: [] } })

  test('connects from the window\'s message when the dashboard can\'t write things down either @channels', async ({ adminApi, page, makeMember }) => {
    await signedInWithStorageBlocked(page, await makeMember({ role: 'Admin' }))
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(integrations, adminApi)
    expect(names).toContain(name)
  })

  test('connects though the dashboard was closed meanwhile @channels', async ({ adminApi, page, makeMember }) => {
    await signedInWithStorageBlocked(page, await makeMember({ role: 'Admin' }))
    const again = await closedWhileInMeta(adminApi, page)
    await expect(again.connectedWhatsAppNumber()).toBeVisible()
    const { name, names } = await connectedNumber(again, adminApi)
    expect(names).toContain(name)
  })
})
