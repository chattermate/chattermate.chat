import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'
import type { FileToSend } from '../support/files'
import { PushNotices } from '../components/push-notices'

/** The inbox sending a reply: POST /sessions/{id}/messages */
const REPLY_SEND = /\/sessions\/[^/]+\/messages$/

/** /conversations — where human agents pick up chats. */
export class InboxPage {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async goto(path = '/conversations'): Promise<void> {
    await this.page.goto(path)
    await expect(this.searchBox).toBeVisible()
  }

  /** The header bell and its notification drawer */
  get notices(): PushNotices {
    return new PushNotices(this.page)
  }

  /**
   * The inbox has no header on wide screens: open the notifications from another
   * page's bell. The drawer loads its list once, as it opens, and a notice is
   * written just after the message that caused it, so open it again until it
   * lists `showing`.
   */
  async openNotificationsFromPeople(showing: string): Promise<void> {
    await step(`Agent opens the notifications from the People page and finds "${showing}"`, async () => {
      await expect(async () => {
        await this.page.goto('/people')
        await this.notices.openDrawer()
        await expect(this.notices.drawer).toContainText(showing, { timeout: 2_000 })
      }).toPass({ timeout: 15_000 })
    })
  }

  get searchBox(): Locator {
    return this.page.getByRole('searchbox', { name: 'Search conversations' })
  }

  /** The views pane (wide screens) */
  get views(): Locator {
    return this.page.getByRole('navigation', { name: 'Inbox views' })
  }

  /** A view in the pane, by its label; its accessible name adds the count ("Waiting for a human, 2") */
  view(label: string): Locator {
    return this.views.getByRole('button', { name: new RegExp(`^${label}(, \\d+)?$`) })
  }

  async openView(label: string): Promise<void> {
    await step(`Agent opens the ${label} view`, async () => {
      await this.view(label).click()
      await expect(this.listTitle).toContainText(label)
    })
  }

  /** The list's heading: the view's name and size */
  get listTitle(): Locator {
    // By id: its text is the view's name, which is what the specs check
    return this.page.locator('#inbox-list-title')
  }

  /** A conversation in the list */
  conversation(customerName: string): Locator {
    return this.page.getByRole('button', { name: `Conversation with ${customerName}`, exact: true })
  }

  /**
   * Finds the customer by name, as an agent does in a busy inbox: the shared
   * test org's queue outgrows a page, and the newest waiting chat sorts last.
   * The list refreshes on its own every 30s; reloading gets a new chat onto it
   * at once. The search stays on, so the views only list this customer.
   */
  async openConversationWith(customerName: string): Promise<void> {
    await step(`Agent opens the chat with ${customerName}`, async () => {
      const item = this.conversation(customerName)
      await expect(async () => {
        await this.page.reload()
        await this.searchBox.fill(customerName)
        await item.click({ timeout: 3_000 })
      }).toPass({ timeout: 30_000 })
      await expect(this.page.getByRole('heading', { name: customerName })).toBeVisible()
    })
  }

  /** One of a customer's conversations, by its title (an email thread's subject) */
  conversationAbout(customerName: string, title: string): Locator {
    return this.conversation(customerName).filter({ hasText: title })
  }

  /** Like openConversationWith, for a customer with several conversations: the one titled `title` */
  async openConversationAbout(customerName: string, title: string): Promise<void> {
    await step(`Agent opens ${customerName}'s chat "${title}"`, async () => {
      const item = this.conversationAbout(customerName, title)
      await expect(async () => {
        await this.page.reload()
        await this.searchBox.fill(customerName)
        await item.click({ timeout: 3_000 })
      }).toPass({ timeout: 30_000 })
      await expect(this.page.getByRole('heading', { name: customerName })).toBeVisible()
    })
  }

  /** Opens the view's first conversation (an org with one chat) */
  async openFirstConversation(): Promise<void> {
    await step('Agent opens the first conversation', async () => {
      await this.page.getByRole('button', { name: /^Conversation with / }).first().click()
      await expect(this.messageInput.or(this.noteBox)).toBeVisible()
    })
  }

  async search(text: string): Promise<void> {
    await this.searchBox.fill(text)
  }

  /**
   * Searches for `text` until `customerName`'s chat is listed. The list
   * refreshes every 30s; reloading picks up a message sent just now.
   */
  async searchFor(text: string, customerName: string): Promise<void> {
    await step(`Agent searches for "${text}" and finds the chat with ${customerName}`, async () => {
      await expect(async () => {
        await this.page.reload()
        await this.searchBox.fill(text)
        await expect(this.conversation(customerName)).toBeVisible({ timeout: 3_000 })
      }).toPass({ timeout: 30_000 })
    })
  }

  /**
   * Opens `view` narrowed to one customer, so a check that their chat is (or
   * isn't) in it holds however many chats the shared test org has piled up
   * past the first page.
   */
  async openViewFor(label: string, customerName: string): Promise<void> {
    await this.openView(label)
    await this.search(customerName)
  }

  async takeOver(): Promise<void> {
    await step('Agent takes over the chat', async () => {
      await this.banner.getByRole('button', { name: 'Take over chat', exact: true }).click()
      await this.page.getByRole('dialog', { name: 'Take over this chat?' }).getByRole('button', { name: 'Take over chat' }).click()
      await expect(this.messageInput).toBeEditable()
    })
  }

  async handBackToAi(): Promise<void> {
    await step('Agent hands the chat back to the AI', async () => {
      await this.banner.getByRole('button', { name: 'Hand back to AI' }).click()
      await expect(this.messageInput).toBeHidden()
    })
  }

  /** Who is answering and the action that changes it (above the thread when yours, else at its foot) */
  get banner(): Locator {
    return this.page.getByRole('status').filter({ hasText: /paused|waiting|answering|handling|closed/ })
      // why CSS: toasts are status regions too, and "Chat closed" would match
      .and(this.page.locator(':not([data-sonner-toast])'))
  }

  /** Where the AI handed over: who, why and when, then its summary */
  get handover(): Locator {
    // By id: the details panel's "Jump to handover summary" scrolls to the same element
    return this.page.locator('#handover')
  }

  async handToTeam(): Promise<void> {
    await step('Agent hands the chat to the team', async () => {
      await this.banner.getByRole('button', { name: 'Hand to my team' }).click()
      await expect(this.banner).toContainText('has been waiting')
    })
  }

  /** The composer's note box (the Note tab) */
  get noteBox(): Locator {
    return this.page.getByRole('textbox', { name: 'Note for your team' })
  }

  /** Leaves a note; `mention` is picked from the @ list after the text. */
  async addNote(text: string, mention?: string): Promise<void> {
    await step(`Agent adds a note "${text}"`, async () => {
      if (!(await this.noteBox.isVisible())) await this.page.getByRole('tab', { name: 'Note' }).click()
      await this.noteBox.fill(text)
      if (mention) {
        // The whole name: the shared test org has many teammates with the same first name
        await this.noteBox.pressSequentially(` @${mention}`)
        await this.page.getByRole('option', { name: mention }).click()
      }
      await this.page.getByRole('button', { name: 'Add note', exact: true }).click()
      await expect(this.note(text)).toBeVisible()
    })
  }

  /** A note in the thread that carries `text` */
  note(text: string): Locator {
    return this.page.getByRole('note').filter({ hasText: text })
  }

  /** What the thread's More actions menu offers (opens it, reads it, closes it) */
  async moreActions(): Promise<string[]> {
    await this.page.getByRole('button', { name: 'More actions' }).click()
    const items = this.page.getByRole('menuitem')
    await expect(items.first()).toBeVisible()
    const labels = (await items.allInnerTexts()).map((label) => label.trim())
    await this.page.keyboard.press('Escape')
    return labels
  }

  /** The app's toasts (vue-sonner renders each as a list item in its live region) */
  /** The toast that says `text` */
  toast(text: string): Locator {
    // why CSS: sonner's toasts carry no role or name of their own
    return this.page.locator('[data-sonner-toast]').filter({ hasText: text })
  }

  /** Gives the open chat to a teammate from the header's assignee menu */
  async assignTo(name: string): Promise<void> {
    await step(`Agent assigns the chat to ${name}`, async () => {
      await this.page.getByRole('button', { name: /Change assignee/ }).click()
      await this.page.getByRole('menuitemradio', { name: new RegExp(name) }).click()
      await expect(this.toast(`Assigned to ${name}`)).toBeVisible()
    })
  }

  /** Close, then the confirmation */
  async closeChat(): Promise<void> {
    await step('Agent closes the chat', async () => {
      await this.page.getByRole('button', { name: 'Close conversation', exact: true }).click()
      await this.confirmClose()
    })
  }

  /**
   * The dashboard's live connection can't come up, as on a network that drops
   * it: the socket is refused from now on, across reloads. Call before goto.
   */
  async loseLiveConnection(): Promise<void> {
    await step('The inbox has no live connection', async () => {
      await this.page.routeWebSocket(/\/socket\.io\//, (ws) => ws.close())
      // socket.io falls back to long-polling over plain HTTP
      await this.page.route(/\/socket\.io\//, (route) => route.abort())
    })
  }

  /** The next close never reaches the server (the connection drops mid-request) */
  async failNextClose(): Promise<void> {
    await this.page.route(/\/sessions\/[^/]+\/close$/, (route) => route.abort('internetdisconnected'), { times: 1 })
  }

  /** The next reply never reaches the server (the connection drops mid-request) */
  async failNextReply(): Promise<void> {
    await this.page.route(REPLY_SEND, (route) => route.abort('internetdisconnected'), { times: 1 })
  }

  /** The next reply reaches the server and is sent, but its answer never comes back */
  async loseNextReplyAnswer(): Promise<void> {
    await this.page.route(REPLY_SEND, async (route) => {
      await route.fetch()
      await route.abort('internetdisconnected')
    }, { times: 1 })
  }

  /** Under one of your replies the server never stored: says so */
  notSent(text: string): Locator {
    return this.agentMessage(text).getByRole('status').filter({ hasText: 'Not sent' })
  }

  /** Sends an unsent reply again */
  async retryReply(text: string): Promise<void> {
    await step(`Agent retries "${text}"`, async () => {
      await this.agentMessage(text).getByRole('button', { name: 'Retry' }).click()
      await expect(this.notSent(text)).toBeHidden()
    })
  }

  /** A line in the open thread that isn't a bubble: the closing message, a handover notice */
  systemLine(text: string): Locator {
    return this.page.getByLabel('Messages', { exact: true }).getByText(text)
  }

  /** Writes a reply and uses Send and close, then confirms the close */
  async sendAndClose(text: string): Promise<void> {
    await step(`Agent replies "${text}" and closes the chat`, async () => {
      await this.messageInput.fill(text)
      await this.page.getByRole('button', { name: 'More send options' }).click()
      await this.page.getByRole('menuitem', { name: 'Send and close' }).click()
      await this.confirmClose()
    })
  }

  async reopen(): Promise<void> {
    await step('Agent reopens the chat', async () => {
      await this.banner.getByRole('button', { name: 'Reopen' }).click()
      await expect(this.banner).not.toContainText('This conversation is closed')
    })
  }

  /** The Edit action under one of your replies */
  editButton(text: string): Locator {
    return this.agentMessage(text).getByRole('button', { name: 'Edit' })
  }

  /** Edits a reply you sent: Enter saves */
  async editReply(text: string, newText: string): Promise<void> {
    await step(`Agent edits "${text}" to "${newText}"`, async () => {
      await this.editButton(text).click()
      const box = this.page.getByRole('textbox', { name: 'Edit your reply' })
      await box.fill(newText)
      await box.press('Enter')
      await expect(box).toBeHidden()
      await expect(this.agentMessage(newText)).toContainText('Edited')
    })
  }

  /** The open thread's heading: the customer's name */
  threadTitle(customerName: string): Locator {
    return this.page.getByRole('heading', { name: customerName })
  }

  get closeDialog(): Locator {
    return this.page.getByRole('dialog', { name: 'Close this conversation?' })
  }

  private async confirmClose(): Promise<void> {
    await this.closeDialog.getByRole('button', { name: 'Close conversation' }).click()
    await expect(this.closeDialog).toBeHidden()
  }

  get shortcutsSheet(): Locator {
    return this.page.getByRole('dialog', { name: 'Keyboard shortcuts' })
  }

  /** The list, by its heading (on a phone it gives way to the thread) */
  get list(): Locator {
    return this.page.getByRole('region', { name: this.listTitleName })
  }

  private get listTitleName(): RegExp {
    return /Your inbox|Waiting for a human|All open|AI handling now|Mentions|Closed|Resolved by AI|Negative sentiment|Snoozed/
  }

  /** On a phone: back from the thread to the list */
  async backToList(): Promise<void> {
    await this.page.getByRole('button', { name: 'Back to conversations' }).click()
  }

  /** A key pressed on the inbox (its shortcuts: J, K, /, ?, Escape) */
  async press(key: string): Promise<void> {
    await this.page.keyboard.press(key)
  }

  async openNoteTab(): Promise<void> {
    await this.page.getByRole('tab', { name: 'Note' }).click()
  }

  /** The dashboard at a phone's width */
  async usePhoneWidth(): Promise<void> {
    await this.page.setViewportSize({ width: 375, height: 812 })
  }

  /** A touch screen with an on-screen keyboard: no hover, a coarse pointer (Chromium's device emulation) */
  async useTouchScreen(): Promise<void> {
    await step('Agent is on a touch screen', async () => {
      const cdp = await this.page.context().newCDPSession(this.page)
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 })
      await expect.poll(() => this.page.evaluate(() => matchMedia('(hover: none) and (pointer: coarse)').matches)).toBe(true)
    })
  }

  /** The handover summary the AI left for the team */
  get handoverSummary(): Locator {
    return this.page.getByRole('region', { name: /Handover summary/ })
  }

  get detailsToggle(): Locator {
    return this.page.getByRole('button', { name: 'Details panel' })
  }

  get details(): Locator {
    return this.page.getByRole('complementary', { name: 'Customer and conversation details' })
  }

  async openDetails(): Promise<void> {
    if (!(await this.details.isVisible())) await this.detailsToggle.click()
    await expect(this.details).toBeVisible()
  }

  /** One of the customer's facts in the details panel (their phone, their ID), by its label */
  customerFact(label: string): Locator {
    // XPath: a definition has no accessible name to tell it from its neighbours, only the term before it
    return this.details.getByRole('term').filter({ hasText: label }).locator('xpath=following-sibling::dd')
  }

  /** Names the open chat's customer from the details panel, opening it first if it is closed. */
  async renameCustomer(name: string): Promise<void> {
    await step(`Agent names the customer "${name}"`, async () => {
      await this.openDetails()
      await this.details.getByRole('button', { name: 'Edit customer name' }).click()
      await this.details.getByLabel('Customer name', { exact: true }).fill(name)
      await this.details.getByRole('button', { name: 'Save' }).click()
      await expect(this.details.getByLabel('Customer name', { exact: true })).toBeHidden()
    })
  }

  async reply(text: string): Promise<void> {
    await step(`Agent replies "${text}"`, async () => {
      await this.messageInput.fill(text)
      await this.page.getByRole('button', { name: 'Send', exact: true }).click()
      await expect(this.page.locator('.message.agent .message-bubble').last()).toContainText(text)
    })
  }

  /** Attaches a file and sends it with `text`, as the agent picking it from their device */
  async replyWithFile(file: FileToSend, text: string): Promise<void> {
    await step(`Agent replies "${text}" with ${file.name}`, async () => {
      // The composer's picker is a hidden <input type="file"> behind its + button
      await this.page.locator('.composer-wrap input[type="file"]')
        .setInputFiles({ name: file.name, mimeType: file.mimeType, buffer: Buffer.from(file.content) })
      await this.messageInput.fill(text)
      await this.page.getByRole('button', { name: 'Send', exact: true }).click()
      await expect(this.agentMessage(text)).toBeVisible()
    })
  }

  /** Types into the reply box as on a keyboard, pressing Enter between the lines */
  async typeReplyLines(lines: string[]): Promise<void> {
    await step(`Agent types ${lines.length} lines, pressing Enter between them`, async () => {
      await this.messageInput.click()
      for (const [i, line] of lines.entries()) {
        if (i > 0) await this.page.keyboard.press('Enter')
        await this.page.keyboard.type(line)
      }
    })
  }

  /** Sends whatever is already in the reply box */
  async sendTyped(): Promise<void> {
    await step('Agent sends the reply', async () => {
      await this.page.getByRole('button', { name: 'Send', exact: true }).click()
      await expect(this.messageInput).toHaveValue('')
    })
  }

  /** The reply box's help center button; shown only when the help center has published articles */
  get helpCenterButton(): Locator {
    return this.page.getByRole('button', { name: 'Find a help center article' })
  }

  /** The details panel's Help center tab, shown when the help center has published articles */
  get helpCenterTab(): Locator {
    return this.details.getByRole('tab', { name: 'Help center' })
  }

  get detailsTab(): Locator {
    return this.details.getByRole('tab', { name: 'Details' })
  }

  /** What the Help center tab shows */
  get helpCenter(): Locator {
    return this.details.getByRole('tabpanel', { name: 'Help center' })
  }

  helpCenterArticle(question: string): Locator {
    return this.helpCenter.getByRole('list', { name: 'Help center articles' }).getByRole('button').filter({ hasText: question })
  }

  /** The open article's actions */
  helpCenterAction(name: 'Add to reply' | 'Add link' | 'Copy text' | 'Copied' | '← All articles'): Locator {
    return this.helpCenter.getByRole('button', { name, exact: true })
  }

  get helpCenterSearch(): Locator {
    return this.helpCenter.getByRole('searchbox', { name: 'Search help center articles' })
  }

  /** From the reply box: opens the details panel at its Help center tab and searches it */
  async searchHelpCenter(text: string): Promise<void> {
    await step(`Agent searches the help center for "${text}" from the reply box`, async () => {
      await this.helpCenterButton.click()
      await expect(this.helpCenterTab).toHaveAttribute('aria-selected', 'true')
      await expect(this.helpCenterSearch).toBeFocused()
      await this.helpCenterSearch.fill(text)
    })
  }

  /** From the details panel: opens it if closed, then its Help center tab, and searches it */
  async searchHelpCenterTab(text: string): Promise<void> {
    await step(`Agent opens the Help center tab and searches for "${text}"`, async () => {
      if (!(await this.details.isVisible())) await this.detailsToggle.click()
      await expect(this.detailsTab).toHaveAttribute('aria-selected', 'true')
      await this.helpCenterTab.click()
      await this.helpCenterSearch.fill(text)
    })
  }

  /** Opens the article from the list to read it */
  async readArticle(question: string): Promise<void> {
    await step(`Agent opens "${question}" to read it`, async () => {
      await this.helpCenterArticle(question).click()
      await expect(this.helpCenter.getByRole('heading', { name: question })).toBeFocused()
    })
  }

  /** Opens the only article the search found, from the keyboard */
  async readTopArticleByKeyboard(question: string): Promise<void> {
    await step(`Agent tabs to "${question}" and presses Enter`, async () => {
      // The search has settled on this one article
      await expect(this.helpCenter.getByRole('list', { name: 'Help center articles' }).getByRole('button')).toHaveCount(1)
      await expect(this.helpCenterArticle(question)).toBeVisible()
      await this.page.keyboard.press('Tab')
      await expect(this.helpCenterArticle(question)).toBeFocused()
      await this.page.keyboard.press('Enter')
      await expect(this.helpCenter.getByRole('heading', { name: question })).toBeFocused()
    })
  }

  async addArticleToReply(how: 'Add to reply' | 'Add link'): Promise<void> {
    await step(`Agent presses ${how}`, async () => {
      await this.helpCenterAction(how).click()
      await expect(this.messageInput).toBeFocused()
    })
  }

  get messageInput(): Locator {
    return this.page.getByPlaceholder('Type a message or paste a screenshot')
  }

  /** The composer's top edge, which drags the box taller or shorter (not on phones) */
  get composerResizeHandle(): Locator {
    return this.page.getByRole('separator', { name: 'Resize the message box' })
  }

  /** Pastes `text` into the reply box from the clipboard, as an agent pastes a long answer */
  async pasteReply(text: string): Promise<void> {
    await step('Agent pastes a long reply', async () => {
      await this.page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
      await this.page.evaluate((value) => navigator.clipboard.writeText(value), text)
      await this.messageInput.focus()
      await this.page.keyboard.press('ControlOrMeta+V')
      await expect(this.messageInput).toHaveValue(text)
    })
  }

  /** The reply box's height on screen, in pixels */
  async replyBoxHeight(): Promise<number> {
    const box = await this.messageInput.boundingBox()
    return Math.round(box?.height ?? 0)
  }

  /** Drags the composer's top edge up by `pixels` (down when negative) */
  async dragComposerTaller(pixels: number): Promise<void> {
    await step(`Agent drags the message box ${pixels}px taller`, async () => {
      const box = await this.composerResizeHandle.boundingBox()
      if (!box) throw new Error('The composer has no resize handle')
      const x = box.x + box.width / 2
      const y = box.y + box.height / 2
      await this.page.mouse.move(x, y)
      await this.page.mouse.down()
      await this.page.mouse.move(x, y - pixels, { steps: 8 })
      await this.page.mouse.up()
    })
  }

  /** The line above the list while Meta blocks replies from a WhatsApp number */
  whatsAppBlockedStrip(): Locator {
    return this.page.getByTestId('whatsapp-blocked-strip')
  }

  async openWhatsAppBlockedFix(): Promise<void> {
    await step('Agent opens how to fix the blocked WhatsApp number', async () => {
      await this.whatsAppBlockedStrip().getByRole('button', { name: 'How to fix' }).click()
    })
  }

  /** The strip's dialog: the steps for each blocked number */
  whatsAppBlockedFix(): Locator {
    return this.page.getByRole('dialog', { name: 'Fix WhatsApp replies' })
  }

  /** The agent's message bubble that carries `text`. */
  agentMessage(text: string): Locator {
    return this.page.locator('.message.agent').filter({ hasText: text })
  }

  /** An AI reply in the open thread */
  aiMessage(text: string): Locator {
    return this.page.locator('.message.bot').filter({ hasText: text })
  }

  /** Under a message that wasn't delivered: why, and what to do */
  deliveryNote(message: Locator): Locator {
    return message.getByRole('note', { name: 'Why it wasn\'t delivered' })
  }

  /** The download link for an attachment in the open chat. */
  attachment(filename: string): Locator {
    return this.page.locator('.attachment-link').filter({ hasText: filename })
  }

  /** A message on the customer's side of the open thread that carries `text`, with any tag above it ("From Grace"). */
  customerMessage(text: string): Locator {
    return this.page.locator('.message.user').filter({ hasText: text })
  }

  /** The bubble also shows a relative time ("less than a minute ago"), so assert with toContainText. */
  lastCustomerMessage(): Locator {
    return this.page.locator('.message.user .message-bubble').last()
  }
}
