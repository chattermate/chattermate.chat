import {
  test, expect, connectWhatsAppNumber, digits, listChannelAccounts, pickInMeta, IntegrationsPage, ON_A_PHONE,
  type ApiClient, type Page, type Response,
} from '@e2e'

// "Which number?": on a phone Meta's window never names the number, and the
// WhatsApp Business Accounts the person ticked can hold several that aren't
// connected yet. The dashboard offers them, and the server connects only one
// from that same signup's list, once (backend services/whatsapp_number_pick).

const PICK = '/channels/meta/whatsapp/signup/number'

/** The connect form for another number (other tests share the org, so the card already manages numbers). */
async function connectFormFor(adminApi: ApiClient, page: Page): Promise<IntegrationsPage> {
  await connectWhatsAppNumber(adminApi)
  const integrations = new IntegrationsPage(page)
  await integrations.goto()
  await integrations.manage('WhatsApp')
  await integrations.addWhatsAppNumber()
  return integrations
}

/** Two new numbers and their WhatsApp Business Account, ticked in Meta's window. */
async function twoNumbersInMeta(page: Page): Promise<{ first: string; second: string }> {
  const first = digits(15)
  const second = digits(15)
  await pickInMeta(page.context(), [first, second, digits(15)])
  return { first, second }
}

/** The choice's id, as the server handed it to the dashboard (it never shows). */
function pickIdFrom(page: Page): Promise<string> {
  return new Promise((resolve) => {
    const read = async (response: Response) => {
      if (!response.url().includes('/channels/meta/signups/')) return
      const body = await response.json().catch(() => null)
      if (body?.status === 'pick_number') {
        page.off('response', read)
        resolve(body.pick_id)
      }
    }
    page.on('response', read)
  })
}

const externalIds = async (adminApi: ApiClient) => (await listChannelAccounts(adminApi)).map((a) => a.external_account_id)

test.describe('choosing which WhatsApp number to connect, on a phone', () => {
  test.use(ON_A_PHONE)

  test('offers each new number, and connects the one chosen @channels', async ({ adminApi, page }) => {
    const { first, second } = await twoNumbersInMeta(page)
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()

    await expect(integrations.whatsAppNumberOption(`+${first}`)).toBeVisible()
    await expect(integrations.whatsAppNumberOption(`+${second}`)).toBeVisible()
    await integrations.chooseWhatsAppNumber(`+${second}`)
    await expect(integrations.connectedWhatsAppNumber()).toContainText(`E2E ${second}`)
    const ids = await externalIds(adminApi)
    expect(ids).toContain(second)
    expect(ids).not.toContain(first)
  })

  test('connects only a number of that signup, once; the same choice again changes nothing @channels', async ({ adminApi, page }) => {
    const { first, second } = await twoNumbersInMeta(page)
    const integrations = await connectFormFor(adminApi, page)
    const pickId = pickIdFrom(page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.whatsAppNumberChoice()).toBeVisible()

    // A number the signup never offered
    const forged = await adminApi.raw('POST', PICK, { data: { pick_id: await pickId, phone_number_id: digits(15) } })
    expect(forged.status()).toBe(400)
    expect((await forged.json()).detail).toBe("That number wasn't part of this signup. Run the setup again.")

    await integrations.chooseWhatsAppNumber(`+${first}`)
    await expect(integrations.connectedWhatsAppNumber()).toBeVisible()
    const connected = (await listChannelAccounts(adminApi)).find((a) => a.external_account_id === first)

    // A second tab sending the same choice: the same number, nothing new
    const again = await adminApi.raw('POST', PICK, { data: { pick_id: await pickId, phone_number_id: first } })
    expect(again.status()).toBe(200)
    expect(String((await again.json()).id)).toBe(connected?.id)
    // Another number on the used choice
    const other = await adminApi.raw('POST', PICK, { data: { pick_id: await pickId, phone_number_id: second } })
    expect(other.status()).toBe(409)
    expect(await externalIds(adminApi)).not.toContain(second)
  })

  test('says to run the setup again when the choice has expired @channels', async ({ adminApi, page }) => {
    const { first } = await twoNumbersInMeta(page)
    const integrations = await connectFormFor(adminApi, page)
    const meta = await integrations.signUpWithMeta()
    await meta.continue()
    await expect(integrations.whatsAppNumberChoice()).toBeVisible()

    // The server keeps a choice 10 minutes: send one it no longer keeps
    await page.route(`**/api/v1${PICK}`, (route) => route.continue({
      postData: JSON.stringify({ pick_id: crypto.randomUUID(), phone_number_id: first }),
    }))
    await integrations.chooseWhatsAppNumber(`+${first}`)
    await expect(integrations.signupError()).toHaveText('That choice has expired. Run the setup again.')
    await expect(integrations.whatsAppNumberChoice()).toHaveCount(0)
    await expect(integrations.whatsAppConnectForm().getByRole('button', { name: 'Continue with Facebook' })).toBeEnabled()
    expect(await externalIds(adminApi)).not.toContain(first)
  })
})
