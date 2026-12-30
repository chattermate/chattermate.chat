import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/**
 * The first-agent setup wizard on /ai-agents: Create -> Teach -> Test -> Launch.
 * Shows by itself while the org has no agents; /ai-agents?setup=1 reopens it at
 * the step the server says the org has reached.
 */
export class SetupWizard {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async resume(): Promise<void> {
    await this.page.goto('/ai-agents?setup=1')
  }

  /** Holds back the wizard's own download, as on a slow connection, until the returned call. */
  async holdDownload(): Promise<() => void> {
    let release: () => void = () => {}
    const released = new Promise<void>((resolve) => { release = resolve })
    await this.page.route('**/assets/AIAgentOnboarding-*.js', async (route) => {
      await released
      await route.continue()
    })
    return release
  }

  /** Every download of the agent list's code from now on: a new customer has no use for it. */
  watchAgentListDownloads(): string[] {
    const downloads: string[] = []
    this.page.on('request', (request) => {
      if (/\/assets\/AgentList-.*\.js/.test(request.url())) downloads.push(request.url())
    })
    return downloads
  }

  /** The page's own spinner, while the wizard is on its way. */
  get loading(): Locator {
    return this.page.getByRole('status', { name: 'Loading' })
  }

  async createAgent(name: string): Promise<void> {
    await step(`Create the first agent "${name}"`, async () => {
      await expect(this.createHeading).toBeVisible()
      await this.agentNameField.fill(name)
      await this.page.getByRole('button', { name: 'Continue' }).click()
      await expect(this.teachHeading).toBeVisible()
    })
  }

  /** Continue on the Teach step, sending whatever sources are staged. */
  async continueFromTeach(): Promise<void> {
    await step('Continue from the Teach step', async () => {
      await this.page.getByRole('button', { name: /^Continue/ }).click()
    })
  }

  async pasteTextInstead(text: string): Promise<void> {
    await step('Paste some text instead of the website', async () => {
      await this.openPasteText()
      await this.pasteTextBox.fill(text)
      await this.page.getByRole('button', { name: 'Add this text' }).click()
    })
  }

  async openPasteText(): Promise<void> {
    await step('Open "Paste some text instead"', async () => {
      await this.pasteTextChoice.click()
    })
  }

  async cancelPasteText(): Promise<void> {
    await step('Cancel pasting text', async () => {
      await this.page.getByRole('button', { name: 'Cancel' }).click()
    })
  }

  /** Picks a PDF in the Teach step's file picker. */
  async uploadPdf(name: string, pdf: Buffer): Promise<void> {
    await step(`Pick the PDF "${name}"`, async () => {
      // The picker is a hidden <input type=file> behind the "Upload PDF" button
      await this.page.locator('input[type="file"]').setInputFiles({ name, mimeType: 'application/pdf', buffer: pdf })
    })
  }

  /** "Looks good" on the Test step, on to Launch. */
  async continueFromTest(): Promise<void> {
    await step('Continue from the Test step', async () => {
      await this.page.getByRole('button', { name: /^Looks good/ }).click()
      await expect(this.launchHeading).toBeVisible()
    })
  }

  /** Takes a staged source (e.g. the signup domain) off the Teach step before it is sent. */
  async unstage(url: string): Promise<void> {
    await step(`Remove "${url}" before sending it`, async () => {
      await this.page.getByRole('button', { name: `Remove ${url}` }).click()
      await expect(this.stagedSource(url)).toHaveCount(0)
    })
  }

  /** Removes a source the agent already has, confirming it. */
  async removeSource(name: string): Promise<void> {
    await step(`Remove "${name}"`, async () => {
      await this.page.getByRole('button', { name: `Remove ${name}` }).click()
      await this.page.getByRole('group', { name: `Remove ${name}` }).getByRole('button', { name: 'Remove' }).click()
    })
  }

  /** The Teach step's note on what it is reading, and how far it has got. */
  get reading(): Locator {
    return this.page.getByRole('status').filter({ hasText: /Reading your|pages? learned/ })
  }

  /** The Teach step saying the agent would have nothing to answer from. */
  get nothingToLearnFrom(): Locator {
    return this.page.getByRole('status').filter({ hasText: 'nothing to answer from' })
  }

  get skipTeachButton(): Locator {
    return this.page.getByRole('button', { name: /^Skip for now/ })
  }

  async finish(): Promise<void> {
    await step('Finish setup', async () => {
      await this.page.getByRole('button', { name: /^Finish & go to dashboard/ }).click()
    })
  }

  async back(): Promise<void> {
    await step('Go back a step', async () => {
      await this.page.getByRole('button', { name: 'Back' }).click()
    })
  }

  /** The step's main button: "Continue", "Continue without it", "Looks good"… */
  get continueButton(): Locator {
    return this.page.getByRole('button', { name: /^Continue/ })
  }

  /** The Test step's note when the agent has learned nothing yet (and why). */
  get knowledgeNotice(): Locator {
    return this.page.getByRole('status').filter({ hasText: "hasn't learned anything" })
  }

  get pasteTextChoice(): Locator {
    return this.page.getByRole('button', { name: 'Paste some text instead' })
  }

  get pasteTextBox(): Locator {
    return this.page.getByLabel('Text about your business')
  }

  /** A sent source on the Teach step, while it is being read. */
  learningSource(name: string): Locator {
    return this.page.getByRole('list', { name: 'Learning' }).getByText(name)
  }

  /** A sent source's row on the Teach step, with how far it has got ("12 pages so far"). */
  learningRow(name: string): Locator {
    return this.page.getByRole('list', { name: 'Learning' }).getByRole('listitem').filter({ hasText: name })
  }

  /** The Test step's note while sources are still being read. */
  get stillReadingNotice(): Locator {
    return this.page.getByText(/Still reading your knowledge/)
  }

  /** A source on the Teach step that has been read. */
  indexedSource(name: string): Locator {
    return this.page.getByRole('list', { name: 'Already added' }).getByText(name)
  }

  /** The Teach step saying a source could not be read. */
  readFailure(name: string): Locator {
    return this.page.getByRole('alert').filter({ hasText: `We couldn't read ${name}` })
  }

  /** A staged source on the Teach step, e.g. the signup domain. */
  stagedSource(url: string): Locator {
    return this.page.getByRole('listitem').filter({ hasText: url })
  }

  /** The explanation shown when a website couldn't be read. */
  get crawlFailure(): Locator {
    return this.page.getByRole('alert').filter({ hasText: "We couldn't read" })
  }

  /** Create's name field, filled in from the business's name for a new agent. */
  get agentNameField(): Locator {
    return this.page.getByLabel('Agent name')
  }

  /** Create's optional fields (picture, instructions, lead capture), hidden until asked for. */
  get moreOptions(): Locator {
    return this.page.getByRole('button', { name: /^More options/ })
  }

  get instructionsField(): Locator {
    return this.page.getByLabel('Personality & instructions')
  }

  get createHeading(): Locator {
    return this.page.getByRole('heading', { name: 'Create your agent' })
  }

  get teachHeading(): Locator {
    return this.page.getByRole('heading', { name: 'Teach it your business' })
  }

  get testHeading(): Locator {
    return this.page.getByRole('heading', { name: 'Try it out' })
  }

  get launchHeading(): Locator {
    return this.page.getByRole('heading', { name: 'Go live' })
  }
}
