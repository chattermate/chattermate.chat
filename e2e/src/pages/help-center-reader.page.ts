import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** /help-center — the help center as the team reads it in the dashboard, public or not. */
export class HelpCenterReaderPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async goto(): Promise<void> {
    await this.page.goto('/help-center')
    await expect(this.heading).toBeVisible()
  }

  get heading(): Locator {
    return this.page.getByRole('heading', { name: 'Help center', level: 1 })
  }

  async search(text: string): Promise<void> {
    await step(`Search the help center for "${text}"`, async () => {
      await this.page.getByRole('searchbox', { name: 'Search help center articles' }).fill(text)
    })
  }

  /** The articles listed under their topics. */
  get articles(): Locator {
    return this.page.getByRole('region').getByRole('listitem').getByRole('link')
  }

  article(question: string): Locator {
    return this.articles.filter({ hasText: question })
  }

  async open(question: string): Promise<void> {
    await step(`Open "${question}"`, async () => {
      await this.article(question).click()
      await expect(this.articleTitle).toHaveText(question)
    })
  }

  /** The open article's question. */
  get articleTitle(): Locator {
    return this.page.getByRole('article').getByRole('heading', { level: 2 })
  }

  get articleBody(): Locator {
    return this.page.getByRole('article')
  }

  async backToArticles(): Promise<void> {
    await this.page.getByRole('link', { name: '← All articles' }).click()
  }

  /** For people who may edit the help center: opens the editor on its Customization tab */
  get customize(): Locator {
    return this.page.getByRole('link', { name: 'Customize' })
  }

  /** For people who may edit the help center */
  get editArticles(): Locator {
    return this.page.getByRole('link', { name: 'Edit articles' })
  }

  /** Only while the help center is public */
  get publicSite(): Locator {
    return this.page.getByRole('link', { name: 'Public site' })
  }

  get askBox(): Locator {
    return this.page.getByRole('textbox', { name: "Question for the help center's AI" })
  }

  async ask(question: string): Promise<void> {
    await step(`Ask the help center's AI "${question}"`, async () => {
      await this.askBox.fill(question)
      await this.page.getByRole('button', { name: 'Ask', exact: true }).click()
    })
  }

  /** The AI's answer to the last question. CSS: the answer paragraph has no role of its own. */
  get answer(): Locator {
    return this.page.locator('.ask__answer')
  }
}
