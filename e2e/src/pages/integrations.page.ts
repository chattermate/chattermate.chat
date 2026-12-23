import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'
import { MetaLoginWindow } from './meta-login.page'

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

  /** In an open connect/manage dialog: the warning that the chosen agent has nothing to answer from. */
  agentKnowledgeNotice(): Locator {
    return this.page.getByRole('dialog').getByRole('status').filter({ hasText: 'This agent has no knowledge yet' })
  }

  /** In an open connect/manage dialog: pick `agentName` without assigning it yet. */
  async chooseAgentInDialog(agentName: string): Promise<void> {
    await step(`Choose ${agentName}`, async () => {
      await this.page.getByRole('dialog').getByLabel('AI agent').selectOption({ label: agentName })
    })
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
  /** In a number's Manage view: what Meta lets the number do */
  numberStatus(): Locator {
    return this.page.getByRole('status', { name: 'Number status' })
  }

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

  /** The Messenger card's connect/manage dialog. */
  messengerConnectForm(): Locator {
    return this.page.getByRole('dialog', { name: 'Connect Messenger' })
  }

  /** In a connect form (WhatsApp's unless named): one-click signup, in Meta's window. */
  /** The steps a one-click connect shows: what to tap in Meta's window, and the one it's on. */
  signupSteps(form: Locator = this.whatsAppConnectForm()): Locator {
    return form.getByRole('list', { name: "What to do in Meta's window" })
  }

  /** The connecting screen's line on what is happening, while Meta's window is open or it finishes. */
  signupProgress(form: Locator = this.whatsAppConnectForm()): Locator {
    return form.getByRole('status')
  }

  /** The connecting screen's way back to the form, while Meta's window is open. */
  async backFromSignup(form: Locator = this.whatsAppConnectForm()): Promise<void> {
    await step('Back from the connecting screen', async () => {
      await form.getByRole('button', { name: 'Back', exact: true }).click()
      await expect(form.getByRole('button', { name: 'Continue with Facebook' })).toBeEnabled()
    })
  }

  async signUpWithMeta(form: Locator = this.whatsAppConnectForm()): Promise<MetaLoginWindow> {
    return step('Continue with Facebook', async () => {
      const opened = this.page.waitForEvent('popup')
      await form.getByRole('button', { name: 'Continue with Facebook' }).click()
      const meta = new MetaLoginWindow(await opened)
      await meta.waitUntilShown()
      return meta
    })
  }

  /** "Which number should ChatterMate answer?": a signup that can be for several numbers. */
  whatsAppNumberChoice(form: Locator = this.whatsAppConnectForm()): Locator {
    return form.getByTestId('whatsapp-number-picker')
  }

  /** One number's row in that choice, by its number as Meta shows it. */
  whatsAppNumberOption(number: string, form: Locator = this.whatsAppConnectForm()): Locator {
    return this.whatsAppNumberChoice(form).getByRole('button').filter({ hasText: number })
  }

  async chooseWhatsAppNumber(number: string, form: Locator = this.whatsAppConnectForm()): Promise<void> {
    await step(`Choose ${number}`, async () => {
      await this.whatsAppNumberOption(number, form).click()
    })
  }

  /** Why a one-click connect didn't go through, as the form says it. */
  signupError(form: Locator = this.whatsAppConnectForm()): Locator {
    return form.getByRole('alert')
  }

  /** "Reconnect" in a connect form whose account Meta stopped accepting: back to its signup. */
  async reconnectInForm(form: Locator = this.whatsAppConnectForm()): Promise<void> {
    await step('Reconnect', async () => {
      await form.getByRole('button', { name: 'Reconnect', exact: true }).click()
    })
  }

  /** A connect form's line naming its account once it is connected (WhatsApp's unless named). */
  connectedAccount(form: Locator = this.whatsAppConnectForm()): Locator {
    return form.getByRole('paragraph').filter({ hasText: /\bis connected\.\s*$/ })
  }

  /** The connect form's line naming the number once it is connected. */
  connectedWhatsAppNumber(): Locator {
    return this.connectedAccount(this.whatsAppConnectForm())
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

  /** The Email card's Manage dialog: every connected inbox. */
  emailInboxes(): Locator {
    return this.page.getByRole('dialog', { name: 'Email inboxes' })
  }

  /** One inbox's row in the Email inboxes dialog, by its address. */
  emailInbox(address: string): Locator {
    return this.emailInboxes().getByRole('listitem').filter({ hasText: address })
  }

  /** "1 of 3 inboxes on your plan", or "2 inboxes connected" with no limit. */
  emailInboxesUsage(): Locator {
    return this.emailInboxes().getByTestId('email-inboxes-usage')
  }

  addEmailInboxButton(): Locator {
    return this.emailInboxes().getByRole('button', { name: 'Add inbox' })
  }

  /** Opens one inbox's settings (Finish setup while no mail has come in,
   *  Assign agent when no agent answers it). */
  async manageEmailInbox(address: string, action: 'Manage' | 'Finish setup' | 'Assign agent' = 'Manage'): Promise<void> {
    await step(`${action} email inbox ${address}`, async () => {
      await this.emailInbox(address).getByRole('button', { name: `${action} ${address}` }).click()
    })
  }

  async disconnectEmailInbox(address: string): Promise<void> {
    await step(`Disconnect email inbox ${address}`, async () => {
      const row = this.emailInbox(address)
      await row.getByRole('button', { name: `Disconnect ${address}` }).click()
      await row.getByRole('button', { name: 'Disconnect', exact: true }).click()
      await expect(row).toHaveCount(0)
    })
  }

  /** From an inbox's agent step back to its settings (address, sending, receiving). */
  async reconfigureEmail(): Promise<void> {
    await step('Change the inbox settings', async () => {
      await this.emailDialog().getByRole('button', { name: 'Reconfigure credentials' }).click()
    })
  }

  async closeEmailDialog(): Promise<void> {
    await step('Close the Email dialog', async () => {
      await this.emailDialog().getByRole('button', { name: 'Close' }).click()
      await expect(this.emailDialog()).toHaveCount(0)
    })
  }

  /** The address field of the Email dialog's settings step. */
  emailAddressField(): Locator {
    return this.emailDialog().getByLabel('Support email address')
  }

  /**
   * Adds another support inbox from the Email card, the way a team adds a
   * second address: Manage, then Add inbox in the inboxes list. Other tests
   * share the org, so the card must already hold an inbox (the spec connects
   * one first); a Connect-or-Manage guess would race the card's own loading.
   */
  async connectEmailInbox(address: string): Promise<void> {
    await step(`Connect the support inbox ${address}`, async () => {
      await this.manage('Email')
      await this.addEmailInboxButton().click()
      const dialog = this.emailDialog()
      await this.emailAddressField().fill(address)
      await dialog.getByRole('button', { name: 'Connect', exact: true }).click()
      // A new inbox is "added" until mail comes through its forwarding
      await expect(dialog).toContainText(`${address} is added.`)
    })
  }

  /** "Connected: receiving email", "Waiting for the test email…" or "Not receiving email yet". */
  emailState(): Locator {
    return this.emailDialog().getByTestId('email-state-title')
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
