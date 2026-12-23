import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** /faq — the help center's questions and answers, and the editor for one. */
export class FaqPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async goto(): Promise<void> {
    await this.page.goto('/faq')
    await expect(this.page.getByRole('heading', { name: 'Help center', level: 1 })).toBeVisible()
  }

  /** The header link to the public site: only there once it is published */
  get viewPublicSite(): Locator {
    return this.page.getByRole('link', { name: 'View public help center' })
  }

  /** Shown in the header while the help center is unpublished */
  get notPublicYet(): Locator {
    return this.page.getByText('Not public yet', { exact: true })
  }

  async publish(): Promise<void> {
    await step('Admin publishes the help center', async () => {
      // The header's button; the site settings panel, when open, has one too
      await this.page.getByRole('button', { name: 'Publish help center' }).first().click()
      await expect(this.viewPublicSite).toBeVisible()
    })
  }

  /** The site settings tab (branding, publishing, domain). */
  get customizationTab(): Locator {
    return this.page.getByRole('tab', { name: 'Customization' })
  }

  /** Opens the site settings tab (branding, publishing, domain). */
  async openCustomization(): Promise<void> {
    await this.customizationTab.click()
    await expect(this.page.getByRole('heading', { name: 'Public help center' })).toBeVisible()
  }

  /** Clicks "View public help center"; returns the tab it opens. */
  async openPublicSite(): Promise<Page> {
    return step('Admin opens the public help center from the dashboard', async () => {
      const [tab] = await Promise.all([this.page.context().waitForEvent('page'), this.viewPublicSite.click()])
      await tab.waitForLoadState()
      return tab
    })
  }

  /** The question field of the FAQ being written */
  get question(): Locator {
    return this.page.getByPlaceholder('Question', { exact: true })
  }

  /** The answer being written. The Markdown editor's box has no accessible name. */
  get answer(): Locator {
    return this.page.locator('.edit-answer textarea')
  }

  async startArticle(question: string): Promise<void> {
    await step(`Admin starts the article "${question}"`, async () => {
      await this.page.getByRole('button', { name: 'Add FAQ' }).click()
      await this.question.fill(question)
    })
  }

  /** The answer as the published page will show it. */
  get preview(): Locator {
    return this.page.getByRole('region', { name: 'Answer preview' })
  }

  async openPreview(): Promise<void> {
    await this.page.getByRole('button', { name: 'Preview', exact: true }).click()
  }

  async save(): Promise<void> {
    await step('Admin saves the article', async () => {
      await this.page.getByRole('button', { name: 'Save', exact: true }).click()
      await expect(this.question).toHaveCount(0)
    })
  }
}
