import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** Said with every fix for a number Meta blocks: the fix is the business's, in Meta */
export const META_SIDE = 'This is a setting in your Meta account, not a ChatterMate issue.'

/** `text` as a literal inside a RegExp (account names carry +, parentheses). */
const escapeRegExp = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** /settings/integrations: one card per integration, with Connect or Manage/Disconnect. */
export class IntegrationsPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async goto(): Promise<void> {
    await this.page.goto('/settings/integrations')
    await expect(this.card('Jira')).toBeVisible()
  }

  card(name: string): Locator {
    return this.page.locator('.integration-card').filter({ has: this.page.getByText(name, { exact: true }) })
  }

  /**
   * Matches the card's "Access expired for …" warning when it names `account`.
   * The warning lists every account that needs reconnecting, and other tests
   * share the org, so this checks for one name within it.
   */
  expiredAccessFor(account: string): RegExp {
    const name = escapeRegExp(account)
    return new RegExp(`Access expired for [^—]*${name}[^—]*— reconnect to resume replies\\.`)
  }

  /** The card's warning for a number the platform won't let send. */
  cannotSendFor(account: string): RegExp {
    const name = escapeRegExp(account)
    return new RegExp(`Meta is blocking replies from [^.]*${name}[^.]*\\. Open it for the fix\\.`)
  }

  /**
   * The card's warning for connected accounts no AI agent answers, when it
   * names `account` (or stands alone, when it is the card's only account).
   * Other tests share the org, so a card often lists several.
   */
  noAgentFor(account: string): RegExp {
    const name = escapeRegExp(account)
    return new RegExp(`No agent(?: on [^:]*${name}[^:]*)?: messages wait in your inbox\\.`)
  }

  /** "Assign agent" on the card's no-agent warning: opens the first account without one. */
  async assignAgentFromCard(name: string): Promise<void> {
    await step(`Assign an agent from the ${name} card`, async () => {
      await this.card(name).getByRole('button', { name: 'Assign agent' }).click()
    })
  }

  /** A connect/manage dialog's notice that no agent answers the account yet. */
  noAgentNotice(): Locator {
    return this.page.getByRole('alert').filter({ hasText: "No agent: messages wait in your inbox." })
  }

  /** In an open connect/manage dialog: route the account to `agentName`. */
  async assignAgentInDialog(agentName: string): Promise<void> {
    await step(`Assign ${agentName}`, async () => {
      const dialog = this.page.getByRole('dialog')
      await dialog.getByLabel('AI agent').selectOption({ label: agentName })
      await dialog.getByRole('button', { name: 'Assign agent' }).click()
      await expect(dialog).toHaveCount(0)
    })
  }

  /** The Manage dialog's explanation of why WhatsApp won't send from a number, quoting Meta. */
  /** The Manage dialog's steps for a number Meta won't let send. */
  sendProblemGuide(): Locator {
    return this.page.getByRole('status').filter({ hasText: META_SIDE })
  }

  /** Opens the card's Manage dialog. */
  async manage(name: string): Promise<void> {
    await step(`Manage ${name}`, async () => {
      await this.card(name).getByRole('button', { name: 'Manage' }).click()
    })
  }

  /** The WhatsApp card's Manage dialog: every connected number. */
  whatsAppNumbers(): Locator {
    return this.page.getByRole('dialog', { name: 'WhatsApp numbers' })
  }

  /** One number's row in the WhatsApp numbers dialog, by its display name. */
  whatsAppNumber(name: string): Locator {
    return this.whatsAppNumbers().getByRole('listitem').filter({ hasText: name })
  }

  /** "1 of 2 numbers on your plan", or "3 numbers connected" with no limit. */
  whatsAppNumbersUsage(): Locator {
    return this.whatsAppNumbers().getByTestId('whatsapp-numbers-usage')
  }

  addWhatsAppNumberButton(): Locator {
    return this.whatsAppNumbers().getByRole('button', { name: 'Add number' })
  }

  /** Opens the connect form for one number (Reconnect when its access expired,
   *  Assign agent when no agent answers it). */
  async manageWhatsAppNumber(name: string, action: 'Manage' | 'Reconnect' | 'Assign agent' = 'Manage'): Promise<void> {
    await step(`${action} WhatsApp number ${name}`, async () => {
      await this.whatsAppNumber(name).getByRole('button', { name: `${action} ${name}` }).click()
    })
  }

  async addWhatsAppNumber(): Promise<void> {
    await step('Add a WhatsApp number', async () => {
      await this.addWhatsAppNumberButton().click()
    })
  }

  async disconnectWhatsAppNumber(name: string): Promise<void> {
    await step(`Disconnect WhatsApp number ${name}`, async () => {
      const row = this.whatsAppNumber(name)
      await row.getByRole('button', { name: `Disconnect ${name}` }).click()
      await row.getByRole('button', { name: 'Disconnect', exact: true }).click()
      await expect(row).toHaveCount(0)
    })
  }

  /** The connect form a WhatsApp number opens: blank for a new number. */
  whatsAppConnectForm(): Locator {
    return this.page.getByRole('dialog', { name: 'Connect WhatsApp' })
  }

  async closeWhatsAppConnectForm(): Promise<void> {
    await step('Close the WhatsApp connect form', async () => {
      await this.whatsAppConnectForm().getByRole('button', { name: 'Close' }).click()
      await expect(this.whatsAppConnectForm()).toHaveCount(0)
    })
  }

  /** The Manage dialog's prompt to reconnect an account Meta stopped accepting. */
  reconnectPrompt(): Locator {
    return this.page.getByText('Meta stopped accepting this account\'s access. Reconnect to resume replies.')
  }

  /** The Email card's connect/manage dialog. */
  emailDialog(): Locator {
    return this.page.getByRole('dialog', { name: /^(Connect|Manage) Email$/ })
  }

  /**
   * Connects another support inbox from the Email card, the way a team adds a
   * second address: Manage, then Reconfigure credentials for a new address.
   * Other tests share the org, so the card must already hold an inbox (the
   * spec connects one first); a Connect-or-Manage guess would race the card's
   * own loading.
   */
  async connectEmailInbox(address: string): Promise<void> {
    await step(`Connect the support inbox ${address}`, async () => {
      await this.manage('Email')
      const dialog = this.emailDialog()
      await dialog.getByRole('button', { name: 'Reconfigure credentials' }).click()
      await dialog.getByLabel('Support email address').fill(address)
      await dialog.getByRole('button', { name: 'Connect', exact: true }).click()
      await expect(dialog).toContainText(`${address} is connected.`)
    })
  }

  /** "Receiving email", "Waiting for the test email…" or "Not receiving email yet". */
  emailState(): Locator {
    return this.emailDialog().getByTestId('email-state')
  }

  /** Where the inbox's mail goes in, when it receives through a webhook. */
  emailWebhookUrl(): Locator {
    return this.emailDialog().getByLabel(/^Webhook URL/)
  }

  /** The line saying where replies are sent from. */
  emailSending(): Locator {
    return this.emailDialog().getByTestId('email-sending')
  }

  emailTestButton(): Locator {
    return this.emailDialog().getByRole('button', { name: /^(Send test email|Send another test|Sending…)$/ })
  }

  async sendEmailTest(): Promise<void> {
    await step('Send the forwarding test email', async () => {
      await this.emailTestButton().click()
    })
  }

  toast(text: string): Locator {
    // why CSS: sonner's toasts carry no role or name of their own
    return this.page.locator('[data-sonner-toast]').filter({ hasText: text })
  }

  /** Starts the integration's OAuth flow; the provider's consent screen sends the browser back here. */
  async connect(name: string): Promise<void> {
    await step(`Connect ${name}`, async () => {
      await this.card(name).getByRole('button', { name: 'Connect' }).click()
      await expect(this.page).toHaveURL(/\/settings\/integrations/)
    })
  }
}
