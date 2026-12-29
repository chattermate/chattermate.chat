import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** /tickets and /tickets/:id. */
export class TicketsPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async goto(): Promise<void> {
    await this.page.goto('/tickets')
    await expect(this.page.getByRole('main').getByRole('heading', { name: 'Tickets', exact: true })).toBeVisible()
  }

  /** Ticket rows are clickable divs; the title is the summary the AI gave. */
  row(title: string): Locator {
    return this.page.locator('.table-row').filter({ hasText: title })
  }

  async open(title: string): Promise<void> {
    await step(`Open ticket "${title}"`, async () => {
      await this.row(title).click()
      await expect(this.page).toHaveURL(/\/tickets\/[^/]+$/)
      await expect(this.status).toBeEnabled()
    })
  }

  /** What happened on the open ticket. CSS: the feed has no role or name. */
  get activity(): Locator {
    return this.page.locator('.activity-feed')
  }

  /** Who the open ticket is for. CSS: the card has no role or name. */
  get customer(): Locator {
    return this.page.locator('.customer-row')
  }

  /** The email typed in the chat that may be someone else's. */
  get unconfirmedEmail(): Locator {
    return this.page.getByRole('note').filter({ hasText: 'not confirmed' })
  }

  async linkUnconfirmedEmail(): Promise<void> {
    await step('Link the customer with the email given in the chat', async () => {
      await this.unconfirmedEmail.getByRole('button', { name: 'Link' }).click()
      await this.page.getByRole('button', { name: 'Save', exact: true }).click()
    })
  }

  /** Comments on the open ticket: a note to the team, or sent to `sendTo`. */
  async comment(body: string, { sendTo }: { sendTo?: string } = {}): Promise<void> {
    await step(`Comment on the ticket${sendTo ? `, to ${sendTo}` : ''}`, async () => {
      await this.activity.getByRole('textbox').fill(body)
      if (sendTo) await this.activity.getByRole('checkbox', { name: `Send to ${sendTo}` }).check()
      await this.activity.getByRole('button', { name: 'Comment' }).click()
      await expect(this.activity.getByText(body)).toBeVisible()
    })
  }

  get status(): Locator {
    return this.page.getByLabel('Status', { exact: true })
  }

  async setStatus(label: string): Promise<void> {
    await step(`Set ticket status to ${label}`, async () => {
      const saved = this.page.waitForResponse((r) => r.request().method() === 'PATCH' && /\/tickets\/[^/]+$/.test(r.url()))
      await this.status.selectOption({ label })
      expect((await saved).ok()).toBe(true)
    })
  }

  /** The label of the selected status option. */
  get statusLabel(): Locator {
    return this.status.locator('option:checked')
  }
}
