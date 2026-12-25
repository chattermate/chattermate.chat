import { expect, type FrameLocator, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** Teaching an agent answers: its Train your AI tab, and the dialog the inbox opens too. */
export class TrainPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async open(agentId: string): Promise<void> {
    await this.page.goto(`/ai-agents?agent=${agentId}&tab=train`)
    await expect(this.page.getByRole('heading', { name: 'Train your AI' })).toBeVisible()
  }

  get dialog(): Locator {
    return this.page.getByRole('dialog', { name: /^(Add answer|Edit answer|Improve this answer)$/ })
  }

  get question(): Locator {
    return this.dialog.getByRole('textbox', { name: 'When a visitor asks' })
  }

  get answer(): Locator {
    return this.dialog.getByRole('textbox', { name: 'The right answer' })
  }

  /** Why the last save was refused. */
  get refusal(): Locator {
    return this.dialog.getByRole('alert')
  }

  row(question: string): Locator {
    return this.page.getByRole('listitem').filter({ hasText: question })
  }

  /** Opens "Improve this answer" on an AI reply in the inbox's open conversation. */
  async improve(reply: string): Promise<void> {
    await step(`Improve the answer "${reply}"`, async () => {
      // A message has no role of its own: found by its text
      const message = this.page.getByLabel('Messages').locator('.message').filter({ hasText: reply })
      await message.getByRole('button', { name: 'Improve this answer' }).click()
      await expect(this.dialog).toBeVisible()
    })
  }

  /** The agent's real chat, in its Test & Preview tab. */
  get preview(): FrameLocator {
    return this.page.frameLocator('iframe[title="Widget Preview"]')
  }

  async openPreview(agentId: string): Promise<void> {
    await this.page.goto(`/ai-agents?agent=${agentId}&tab=preview`)
    await expect(this.preview.getByPlaceholder(/message/i)).toBeVisible()
  }

  async askInPreview(question: string): Promise<void> {
    await step(`Ask "${question}" in the preview`, async () => {
      const box = this.preview.getByPlaceholder(/message/i)
      await box.fill(question)
      await box.press('Enter')
    })
  }

  /** Opens "Improve this answer" on the preview's latest reply. */
  async improveInPreview(): Promise<void> {
    await step('Improve the latest answer in the preview', async () => {
      await this.preview.getByRole('button', { name: 'Improve this answer' }).last().click()
      await expect(this.dialog).toBeVisible()
    })
  }

  async write(text: { question?: string; answer?: string }): Promise<void> {
    await step('Write the answer', async () => {
      if (text.question !== undefined) await this.question.fill(text.question)
      if (text.answer !== undefined) await this.answer.fill(text.answer)
      await this.dialog.getByRole('button', { name: /^Save/ }).click()
    })
  }

  async add(question: string, answer: string): Promise<void> {
    await this.page.getByRole('button', { name: 'Add answer' }).click()
    await this.write({ question, answer })
  }

  async replaceWithMine(): Promise<void> {
    await this.refusal.getByRole('button', { name: 'Replace it with mine' }).click()
  }

  async expectSaved(): Promise<void> {
    await expect(this.page.getByText('Saved. Your AI will use this answer.').first()).toBeVisible()
    await expect(this.dialog).toBeHidden()
  }

  async expectSavedFromPreview(): Promise<void> {
    await expect(this.page.getByText('Saved. Ask again to see the new answer.')).toBeVisible()
    await expect(this.dialog).toBeHidden()
  }

  async switchOff(question: string): Promise<void> {
    await step(`Switch off "${question}"`, async () => {
      await this.row(question).getByRole('switch').click()
      await expect(this.row(question)).toContainText('Not used in answers')
    })
  }

  async remove(question: string): Promise<void> {
    await step(`Delete "${question}"`, async () => {
      await this.row(question).getByRole('button', { name: `More for: ${question}` }).click()
      await this.page.getByRole('menuitem', { name: 'Delete' }).click()
      await this.page.getByRole('dialog', { name: 'Delete this answer?' }).getByRole('button', { name: 'Delete' }).click()
      await expect(this.row(question)).toBeHidden()
    })
  }
}
