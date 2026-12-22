import { expect, type Locator, type Page } from '@playwright/test'
import { SingleSignOn } from '../components/single-sign-on'
import { step } from '../support/step'

export class LoginPage {
  readonly page: Page
  readonly sso: SingleSignOn

  constructor(page: Page) {
    this.page = page
    this.sso = new SingleSignOn(page)
  }

  /** /login, optionally from a link carrying utm_* / ref. */
  async goto(query: Record<string, string> = {}): Promise<void> {
    const search = new URLSearchParams(query).toString()
    await this.page.goto(search ? `/login?${search}` : '/login')
    await expect(this.page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  }

  async signIn(email: string, password: string): Promise<void> {
    await step(`Sign in as ${email}`, async () => {
      await this.page.getByLabel('Email', { exact: true }).fill(email)
      await this.page.getByLabel('Password', { exact: true }).fill(password)
      await this.page.getByRole('button', { name: 'Sign In' }).click()
    })
  }

  get error(): Locator {
    return this.page.getByRole('alert')
  }

  /** Good news that isn't a sign-in, like a Microsoft directory admin's approval. */
  get notice(): Locator {
    return this.page.getByRole('status')
  }
}
