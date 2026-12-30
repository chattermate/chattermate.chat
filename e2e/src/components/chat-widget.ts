import { expect, type Frame, type FrameLocator, type Locator, type Page, type Request, type WebSocketRoute } from '@playwright/test'
import { env } from '../env'
import { unique } from '../support/ids'
import { step } from '../support/step'
import type { FileToSend } from '../support/files'

/**
 * How long after an open the panel focuses its field: frontend usePanelVisibility's
 * OPEN_FOCUS_DELAY_MS. Kept in step with it, as e2e doesn't import the app's source.
 */
const OPEN_FOCUS_DELAY_MS = 520

export interface EmbedOptions {
  /** window.chattermateConfig — launcher, displayMode, position, trigger, … */
  config?: Record<string, unknown>
  /** window.chattermateToken, for agents that require token auth. */
  token?: string
  /** Put a `[data-chattermate-open]` button on the page. */
  withTriggerButton?: boolean
  /** Put the site's own search box on the page (hostSearchBox). */
  withSearchBox?: boolean
  /** Open the site under its second origin (env.customerSiteOtherUrl). */
  onOtherOrigin?: boolean
  /** The dashboard's iframe snippet instead of the script: the chat is already open. */
  snippet?: 'script' | 'iframe'
  /**
   * The last release's loader (srcdoc + cross-origin /data), as a browser that cached
   * it still runs, on the site's legacy origin (env.customerSiteLegacyUrl).
   */
  legacyLoader?: boolean
  /**
   * A hardened site's Content-Security-Policy (default-src 'none'; our script and API
   * allowed). `frameSrc` lists the origins it lets frame; without our frame host the
   * widget falls back to running inside the page, which fetches the widget
   * cross-origin, so that case runs on the CORS-listed legacy origin.
   */
  strictCsp?: { frameSrc: string[], onUnlistedOrigin?: boolean, nonceOnly?: boolean }
  /**
   * The site's `tokenProvider`: what its server answers when the widget asks for a
   * fresh conversation token. Counted in tokenRequests.
   */
  tokenProvider?: () => Promise<string>
  /** The site registers its in-app actions (open_page, send_invoice, set_currency, slow_open, fail_task). */
  withActions?: boolean
  /** ChatterMate.setContext(context) from the site's code. */
  context?: Record<string, unknown>
  /** ChatterMate.prompt(prompt) from the site's code. */
  prompt?: { message: string; suggestions?: string[]; open?: boolean }
  /** The page is a Shopify storefront of this shop, with a cart. */
  shopifyStore?: string
  /** ...and this product's page there, by its handle (services/shopify-catalog.ts). */
  productPage?: string
  /** ...or its cart page. */
  cartPage?: boolean
  /** What the shopper told that store's cookie banner; unset: the store has none. */
  consent?: 'given' | 'refused'
  /** The store's cookie banner is up. */
  cookieBanner?: boolean
  /**
   * A first visit on a slow network: the frame page loads, but the widget's bundle is
   * held back (so the widget inside never starts) until letChatLoad().
   */
  chatHeldBack?: boolean
}

type JsApiMethod = 'open' | 'close' | 'toggle' | 'isOpen' | 'showLauncher' | 'hideLauncher' | 'identify' | 'logout'

/** A request the widget frame made, with the Cookie header the browser sent along. */
export interface FrameRequest {
  /** `start`: the frame's /bootstrap. `socket`: the live chat's socket.io handshake. */
  kind: 'start' | 'socket'
  url: string
  cookie: string | null
}

/** The widget's live chat connection, from watchConnection(). */
export interface ChatConnection {
  /** The conversation token the widget connected with last. */
  token(): string
  /** Cuts the connection the way a network blip does; the widget dials again on its own. */
  drop(): Promise<void>
}

/** A widget start held back by failNextStart(), until it is let through to fail. */
export interface HeldStart {
  /** Answers the held /bootstrap with the error now. */
  fail(): Promise<void>
}

const header = (headers: Record<string, string> | undefined, name: string): string | null => {
  const found = Object.entries(headers ?? {}).find(([key]) => key.toLowerCase() === name)
  return found ? found[1] : null
}

/**
 * The customer's view: a pretend website with the widget embedded exactly the way the
 * dashboard's install snippet does it, and the chat inside the widget's iframe.
 *
 * Why CSS here: the loader's launcher (#chattermate-button) and the widget's message
 * bubbles have no accessible role or name yet. Keeping those selectors in this one
 * file means adding aria-labels later is a one-file change.
 */
export class ChatWidget {
  readonly page: Page
  readonly widgetId: string
  /** Who this visitor says they are when the widget asks (contact form, lead details). */
  readonly customer: { name: string; email: string }
  private readonly frame: FrameLocator
  private starts = 0
  private authorizationCount = 0
  private framesServed = 0
  // Lets a bundle held back by embed({ chatHeldBack }) through
  private releaseHeldChat: () => void = () => {}
  private tokenAnswers = 0
  private tokenProviderExposed = false

  /** `customer` defaults to a new, unique visitor. */
  constructor(page: Page, widgetId: string, customer?: { name: string; email: string }) {
    this.page = page
    this.widgetId = widgetId
    const id = unique('customer')
    this.customer = customer ?? { name: `Customer ${id}`, email: `${id}@example.com` }
    this.frame = page.frameLocator('iframe.chattermate-iframe')
    page.on('request', (request) => {
      if (this.isStart(request)) this.starts++
      if (this.isAuthorization(request)) this.authorizationCount++
    })
    page.on('response', (response) => {
      // The frame page itself, not the redirect hop to the frame host
      if (this.isFramePage(response.url()) && (response.status() < 300 || response.status() >= 400)) this.framesServed++
    })
  }

  private isStart(request: Request): boolean {
    return request.method() === 'POST' && new URL(request.url()).pathname.endsWith(`/widgets/${this.widgetId}/bootstrap`)
  }

  private isAuthorization(request: Request): boolean {
    return request.method() === 'GET' && new URL(request.url()).pathname.endsWith(`/widgets/${this.widgetId}`)
  }

  private isFramePage(url: string): boolean {
    return url.startsWith('http') && new URL(url).pathname.endsWith(`/widgets/${this.widgetId}/frame`)
  }

  /** How many times the widget asked to start (/bootstrap) on this page so far. */
  get startAttempts(): number {
    return this.starts
  }

  /** How many times the widget's frame page was served on this page so far (each try at loading it). */
  get frameLoads(): number {
    return this.framesServed
  }

  /** How many times the widget authorized the visitor (GET /widgets/{id}) on this page so far. */
  get authorizations(): number {
    return this.authorizationCount
  }

  /** How many times the site's tokenProvider was asked for a token. */
  get tokenRequests(): number {
    return this.tokenAnswers
  }

  /**
   * The first authorization answer that would bind the visitor to a customer
   * arrives without its token (a browser served an earlier stored answer, as one
   * did in production), so the widget dials the socket with the page's anonymous
   * token. Call before embed().
   */
  async loseFirstAuthorization(): Promise<void> {
    let lost = false
    await this.page.route(new RegExp(`/api/v1/widgets/${this.widgetId}(\\?|$)`), async (route) => {
      if (lost || route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch()
      const answer = await response.json()
      if (answer.token) {
        lost = true
        delete answer.token
      }
      await route.fulfill({ response, json: answer })
    })
    // A starting widget gets that first answer inside /bootstrap's (widgetData)
    await this.page.route(`**/widgets/${this.widgetId}/bootstrap`, async (route) => {
      if (lost || !this.isStart(route.request())) return route.fallback()
      const response = await route.fetch()
      const answer = await response.json()
      if (answer.widgetData?.data?.token) {
        lost = true
        delete answer.widgetData.data.token
      }
      await route.fulfill({ response, json: answer })
    })
  }

  /**
   * Passes the widget's socket.io connections through, noting the token each one
   * authenticates with, so a test can cut them. Call before embed().
   */
  async watchConnection(): Promise<ChatConnection> {
    const open: WebSocketRoute[] = []
    let token = ''
    await this.page.routeWebSocket(/\/socket\.io\//, (ws) => {
      const server = ws.connectToServer()
      open.push(ws)
      ws.onMessage((message) => {
        // Forwarded first: a frame this can't read must still reach the backend
        server.send(message)
        // socket.io's namespace connect: `40/widget,{"conversation_token": …}`
        const connect = /^40\/widget,(\{.*\})$/.exec(String(message))
        if (!connect) return
        try {
          token = JSON.parse(connect[1]).conversation_token ?? token
        } catch {
          // not a connect payload after all
        }
      })
    })
    return {
      token: () => token,
      drop: async () => {
        await step('The visitor\'s connection drops', async () => {
          for (const ws of open.splice(0)) await ws.close()
        })
      },
    }
  }

  /**
   * The visitor's address, as a proxy reports it. The backend never rate limits its
   * own machine, which is where every test browser is. Call before embed().
   */
  async visitFrom(ip: string): Promise<void> {
    await this.page.setExtraHTTPHeaders({ 'X-Forwarded-For': ip })
  }

  /** Opens the pretend customer site (services/customer-site) with this widget embedded. */
  async embed(options: EmbedOptions = {}): Promise<void> {
    await step('Customer opens a site with the widget', async () => {
      const params = new URLSearchParams({ widget: this.widgetId })
      if (options.config) params.set('config', JSON.stringify(options.config))
      if (options.token) params.set('token', options.token)
      if (options.withTriggerButton) params.set('trigger', '1')
      if (options.withSearchBox) params.set('search', '1')
      if (options.snippet) params.set('snippet', options.snippet)
      if (options.withActions) params.set('actions', '1')
      if (options.context) params.set('context', JSON.stringify(options.context))
      if (options.prompt) params.set('prompt', JSON.stringify(options.prompt))
      if (options.shopifyStore) params.set('shopify', options.shopifyStore)
      if (options.consent) params.set('consent', options.consent)
      if (options.cookieBanner) params.set('banner', '1')
      if (options.tokenProvider) {
        params.set('tokenProvider', '1')
        await this.answerTokenRequests(options.tokenProvider)
      }
      let inPageFallback = false
      if (options.strictCsp) {
        params.set('csp', options.strictCsp.nonceOnly ? 'nonce' : 'strict')
        if (options.strictCsp.frameSrc.length) params.set('frameSrc', options.strictCsp.frameSrc.join(' '))
        else if (!options.strictCsp.onUnlistedOrigin) {
          inPageFallback = true
          params.set('loader', 'current')
        }
      }
      const site = options.legacyLoader || inPageFallback ? env.customerSiteLegacyUrl
        : options.onOtherOrigin ? env.customerSiteOtherUrl : env.customerSiteUrl
      const path = options.productPage ? `/products/${options.productPage}` : options.cartPage ? '/cart' : '/'
      if (options.chatHeldBack) {
        const held = new Promise<void>((resolve) => { this.releaseHeldChat = resolve })
        await this.page.route('**/assets/widget.js**', async (route) => {
          await held
          await route.continue()
        })
        // The held bundle keeps the page's load event from firing
        await this.page.goto(`${site}${path}?${params}`, { waitUntil: 'domcontentloaded' })
        return
      }
      await this.page.goto(`${site}${path}?${params}`)
    })
  }

  /**
   * The chat's open motion has played: the panel moves focus into its composer only
   * after it (OPEN_FOCUS_DELAY_MS). Checking that focus stayed somewhere else has to
   * wait past that; a timer in the page, as there is no event to wait for.
   */
  async waitForOpenMotion(): Promise<void> {
    await this.page.evaluate((ms) => new Promise((resolve) => setTimeout(resolve, ms)), OPEN_FOCUS_DELAY_MS * 2)
  }

  /** The slow network catches up: the bundle held back by embed({ chatHeldBack }) arrives. */
  async letChatLoad(): Promise<void> {
    await step('The chat finishes loading', async () => {
      this.releaseHeldChat()
    })
  }

  /** The visitor comes back to the site with `token` kept from an earlier visit. */
  async returnWithStoredToken(token: string): Promise<void> {
    await step('Customer comes back to the site', async () => {
      // The loader's own storage key (chattermate.js tokenKey)
      await this.page.evaluate((stored) => localStorage.setItem('ctid', stored), token)
      await this.page.reload()
    })
  }

  /**
   * The visitor comes back to the site on a network so slow that the chat itself
   * never arrives: the widget frame's request is held for the rest of the test.
   */
  async returnWithChatHeldBack(): Promise<void> {
    await step('Customer comes back while the chat is slow to load', async () => {
      await this.page.route(`**/widgets/${this.widgetId}/frame**`, () => new Promise<void>(() => {}))
      // The held frame keeps the page's load event from firing
      await this.page.reload({ waitUntil: 'domcontentloaded' })
    })
  }

  /** Opens a page that already carries this widget, e.g. a help center article. */
  async visit(url: string): Promise<void> {
    await step(`Customer opens ${url}`, async () => {
      await this.page.goto(url)
    })
  }

  /** The page's tokenProvider calls window.chattermateE2eToken (services/customer-site). */
  private async answerTokenRequests(mint: () => Promise<string>): Promise<void> {
    if (this.tokenProviderExposed) return
    this.tokenProviderExposed = true
    await this.page.exposeFunction('chattermateE2eToken', async () => {
      this.tokenAnswers++
      return mint()
    })
  }

  /**
   * The widget's next start (/bootstrap) is held, then fails with `status` once
   * fail() is called: a server outage that lands while the visitor is looking. Later
   * starts go through. Call before embed().
   */
  async failNextStart(status = 500): Promise<HeldStart> {
    let release!: () => void
    const released = new Promise<void>((resolve) => { release = resolve })
    let answered!: () => void
    const done = new Promise<void>((resolve) => { answered = resolve })
    let used = false
    await this.page.route(`**/widgets/${this.widgetId}/bootstrap`, async (route) => {
      if (used || !this.isStart(route.request())) return route.fallback()
      used = true
      await released
      await route.fulfill({ status, json: { detail: 'Internal Server Error' } })
      answered()
    })
    return {
      fail: async () => {
        release()
        await done
      },
    }
  }

  /**
   * Records the widget frame's start (/bootstrap) and socket.io handshake requests
   * with the Cookie header each carried. Call before embed(). The handshake is read
   * through the frame's own DevTools session (the frame runs in its own process
   * when it is on another site), attached while its start is held for a moment.
   * Chromium only (DevTools protocol).
   */
  async recordFrameRequests(): Promise<() => FrameRequest[]> {
    const seen: FrameRequest[] = []
    const sockets = new Map<string, FrameRequest>()
    this.page.on('requestfinished', async (request) => {
      if (!this.isStart(request)) return
      seen.push({ kind: 'start', url: request.url(), cookie: header(await request.allHeaders(), 'cookie') })
    })
    const watch = async (frame: Frame | null) => {
      const context = this.page.context()
      // A same-site frame shares the page's session; newCDPSession refuses it
      const session = await (frame ? context.newCDPSession(frame).catch(() => context.newCDPSession(this.page)) : context.newCDPSession(this.page))
      const socket = (requestId: string) => {
        if (!sockets.has(requestId)) {
          const entry: FrameRequest = { kind: 'socket', url: '', cookie: null }
          sockets.set(requestId, entry)
          seen.push(entry)
        }
        return sockets.get(requestId)!
      }
      session.on('Network.webSocketCreated', ({ requestId, url }) => { socket(requestId).url = url })
      // The headers as sent, and the raw ones the network stack reports back
      session.on('Network.webSocketWillSendHandshakeRequest', ({ requestId, request }) => {
        const entry = socket(requestId)
        entry.cookie ??= header(request.headers, 'cookie')
      })
      session.on('Network.webSocketHandshakeResponseReceived', ({ requestId, response }) => {
        const entry = socket(requestId)
        entry.cookie ??= header(response.requestHeaders, 'cookie')
      })
      await session.send('Network.enable')
    }
    await this.page.route(`**/widgets/${this.widgetId}/bootstrap`, async (route) => {
      if (this.isStart(route.request())) await watch(route.request().frame())
      await route.fallback()
    })
    return () => seen.map((request) => ({ ...request }))
  }

  /** Names of the cookies this browser holds for the host the widget's frame runs on. */
  async cookiesOnFrameHost(): Promise<string[]> {
    const origin = this.frameOrigin()
    if (!origin) throw new Error('the widget frame is not on the page')
    const { hostname } = new URL(origin)
    const cookies = await this.page.context().cookies()
    return cookies.filter((c) => {
      const domain = c.domain.replace(/^\./, '')
      return hostname === domain || hostname.endsWith(`.${domain}`)
    }).map((c) => c.name)
  }

  /** Whether the widget was built inside the page (srcdoc) rather than framed from our origin. */
  async runsInPage(): Promise<boolean> {
    return (await this.page.locator('iframe.chattermate-iframe').getAttribute('srcdoc')) !== null
  }

  /** The origin the widget's frame runs on (the frame host, or the API's own origin). */
  frameOrigin(): string | null {
    const frame = this.page.frames().find((f) => this.isFramePage(f.url()))
    return frame ? new URL(frame.url()).origin : null
  }

  async open(): Promise<void> {
    await step('Customer opens the chat', async () => {
      await this.launcher.click()
      await this.expectReady()
    })
  }

  /** Opens the chat of an agent that asks for an email before the conversation. */
  async openToEmailGate(): Promise<void> {
    await step('Customer opens the chat and is asked for an email', async () => {
      await this.launcher.click()
      await expect(this.emailGate).toBeVisible()
    })
  }

  /** Answers the email gate with this visitor's email; the chat is then ready. */
  async giveEmail(): Promise<void> {
    await step(`Customer gives ${this.customer.email}`, async () => {
      await this.emailGate.fill(this.customer.email)
      await this.frame.getByRole('button', { name: 'Continue to chat' }).click()
      // The redesigned widget keeps its message box usable beside the email card, so
      // "ready" is the email taken (the card gone), not just an editable box.
      await expect(this.emailGate).toBeHidden()
      await this.expectReady()
    })
  }

  /** Opens an "Ask anything" agent: its answer panel, not the chat window. */
  async openAskAnything(): Promise<void> {
    await step('Customer opens the Ask anything panel', async () => {
      await this.launcher.click()
      await expect(this.askBox).toBeEditable()
    })
  }

  async ask(text: string): Promise<void> {
    await step(`Customer asks "${text}"`, async () => {
      await this.askBox.fill(text)
      await this.askBox.press('Enter')
    })
  }

  /** The chat is connected and accepting messages ("Connecting..." until the socket is up). */
  async expectReady(): Promise<void> {
    await expect(this.messageInput).toBeEditable()
  }

  async send(text: string): Promise<void> {
    await step(`Customer sends "${text}"`, async () => {
      await this.messageInput.fill(text)
      await this.messageInput.press('Enter')
      await expect(this.customerMessages.last()).toHaveText(text)
    })
  }

  /**
   * Types `text` and taps the message box's button at once, as a visitor on a phone
   * does: whatever the button shows at that moment, not after waiting for it to change.
   */
  async tapSend(text: string): Promise<void> {
    await step(`Customer taps send for "${text}"`, async () => {
      await this.messageInput.fill(text)
      await this.composerButton.click()
      await expect(this.customerMessages.last()).toHaveText(text)
    })
  }

  /** Attaches a file and sends it with `text`, as a visitor picking it from their device. */
  async sendFile(file: FileToSend, text: string): Promise<void> {
    await step(`Customer sends ${file.name}`, async () => {
      await this.frame.locator('input[type="file"]').setInputFiles({ name: file.name, mimeType: file.mimeType, buffer: Buffer.from(file.content) })
      await this.messageInput.fill(text)
      // Not Enter: Send waits for the upload
      await this.sendButton.click()
      await expect(this.customerMessages.last()).toContainText(text)
    })
  }

  /** Fills the "Before we connect you to a teammate" form the widget shows on handover. */
  async shareContactDetails(): Promise<void> {
    await step('Customer shares contact details', async () => {
      const form = this.contactForm
      await expect(form).toBeVisible()
      await form.getByLabel('Email').fill(this.customer.email)
      await form.getByLabel('Name').fill(this.customer.name)
      await form.getByRole('button', { name: 'Submit' }).click()
      await expect(form.getByRole('button', { name: 'Submit' })).toBeHidden()
    })
  }

  /** The email form that follows an Offline agent's message (backend contact_capture OFFLINE_FORM_TEXT). */
  get offlineEmailForm(): Locator {
    return this.frame.locator('.form-message').filter({ hasText: 'Leave your email' })
  }

  /** Leaves the visitor's email in the form an Offline agent's message asks with. */
  async leaveEmail(): Promise<void> {
    await step(`Customer leaves ${this.customer.email}`, async () => {
      const form = this.offlineEmailForm
      await expect(form).toBeVisible()
      await form.getByLabel('Email').fill(this.customer.email)
      await form.getByRole('button', { name: 'Submit' }).click()
      await expect(form.getByRole('button', { name: 'Submit' })).toBeHidden()
    })
  }

  /** The thumbs-up of every answer the visitor can rate. */
  get helpfulButtons(): Locator {
    return this.frame.getByRole('button', { name: 'Helpful', exact: true })
  }

  /** Rates the finished chat; `stars` is 1–5. */
  async rate(stars: number, feedback?: string): Promise<void> {
    await step(`Customer rates the chat ${stars}/5`, async () => {
      await this.frame.getByRole('button', { name: `${stars} out of 5`, exact: true }).click()
      if (feedback) await this.frame.getByPlaceholder('Please share your feedback (optional)').fill(feedback)
      await this.frame.getByRole('button', { name: 'Submit Rating' }).click()
    })
  }

  /** The same visitor in another tab of the same browser: same site storage, same token. */
  async inAnotherTab(): Promise<ChatWidget> {
    return new ChatWidget(await this.page.context().newPage(), this.widgetId, this.customer)
  }

  /** Presses Escape with the chat's message box focused, inside the widget's frame. */
  async pressEscapeInChat(): Promise<void> {
    await step('Customer presses Escape in the chat', async () => {
      await this.messageInput.press('Escape')
    })
  }

  /** Calls the public `window.ChatterMate` API the host page uses. */
  async api(method: JsApiMethod, ...args: unknown[]): Promise<unknown> {
    await this.page.waitForFunction(() => 'ChatterMate' in window)
    return this.page.evaluate(
      ({ method, args }) => (window as unknown as { ChatterMate: Record<string, (...a: unknown[]) => unknown> }).ChatterMate[method](...args),
      { method, args },
    )
  }

  /** The site's own search box (embed with withSearchBox). */
  get hostSearchBox(): Locator {
    return this.page.getByRole('searchbox', { name: 'Search the store' })
  }

  /** The page's own "Chat with us" button (embed with withTriggerButton). */
  get hostChatButton(): Locator {
    return this.page.getByRole('button', { name: 'Chat with us' })
  }

  get launcher(): Locator {
    return this.page.locator('#chattermate-button')
  }

  /** Whether the launcher has been revealed: until then it is in the page but transparent. */
  async launcherShown(): Promise<boolean> {
    return this.launcher.evaluate((button) => !button.classList.contains('chattermate-pending'))
  }

  /** The launcher's chosen icon (an inline SVG); absent while it shows the default dots. */
  get launcherIcon(): Locator {
    return this.launcher.locator('.cm-icon svg')
  }

  /** The launcher's uploaded logo. */
  get launcherLogo(): Locator {
    return this.launcher.locator('.cm-icon img')
  }

  /** True once the launcher's logo has decoded (a broken image has no natural width). */
  async launcherLogoLoaded(): Promise<boolean> {
    return this.launcherLogo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)
  }

  /** The default three dots. */
  get launcherDots(): Locator {
    return this.launcher.locator('.cm-dots')
  }

  /** The launcher's running CSS animation, `none` when still. */
  async launcherAnimation(): Promise<string> {
    return this.launcher.evaluate((button) => getComputedStyle(button).animationName)
  }

  /** The suite runs with reduced motion; this visitor's browser doesn't ask for it. */
  async allowMotion(): Promise<void> {
    await this.page.emulateMedia({ reducedMotion: 'no-preference' })
  }

  /** Puts the chat away with its own button. */
  async minimize(): Promise<void> {
    await step('Customer closes the chat', async () => {
      await this.frame.getByRole('button', { name: 'Minimize chat' }).click()
      await expect(this.panel).not.toHaveClass(/active/)
    })
  }

  async openWithKeyboard(): Promise<void> {
    await step('Customer opens the chat from the keyboard', async () => {
      await this.launcher.focus()
      await this.page.keyboard.press('Enter')
      await expect(this.panel).toHaveClass(/active/)
    })
  }

  /** Inside the widget frame, for page objects of parts this class doesn't know. */
  get content(): FrameLocator {
    return this.frame
  }

  /** The card a store's chat puts by the launcher, on the site's page. */
  get launcherCard(): Locator {
    return this.page.locator('#chattermate-card')
  }

  /** The chat panel; it carries `.active` while open. */
  get panel(): Locator {
    return this.page.locator('#chattermate-container')
  }

  /** The chat window's outline the loader draws while the widget inside is still starting. */
  get loadingWindow(): Locator {
    return this.panel.getByRole('status').filter({ hasText: 'Loading chat…' })
  }

  /** The loading outline's close button (inside the panel: the open launcher has the same name). */
  get loadingWindowClose(): Locator {
    return this.panel.getByRole('button', { name: 'Close chat' })
  }

  /**
   * Which design the site was served: the loader frames the redesigned widget's
   * panel differently. CSS: the loader marks that container with .cm-v2, nothing
   * a visitor can name.
   */
  async design(): Promise<1 | 2> {
    return (await this.panel.getAttribute('class'))?.split(/\s+/).includes('cm-v2') ? 2 : 1
  }

  /** Shown by the loader instead of a chat when the widget refuses to load (e.g. no token). */
  get unavailableNotice(): Locator {
    return this.page.getByText('Chat Unavailable')
  }

  /** What the "Chat Unavailable" card says went wrong. CSS: the card's text has no role. */
  get unavailableReason(): Locator {
    return this.page.locator('.chattermate-error-message')
  }

  /** The email field an email-first agent shows before the chat. */
  get emailGate(): Locator {
    return this.frame.getByPlaceholder('you@example.com', { exact: true })
  }

  /** The "Ask anything" panel's question box ("Connecting..." until the socket is up). */
  get askBox(): Locator {
    return this.frame.getByPlaceholder('Ask me anything...', { exact: true })
  }

  /** Answers in the "Ask anything" panel. CSS: the answers have no role or name. */
  lastAnswer(): Locator {
    return this.frame.locator('.askai__answer').last()
  }

  /** What the visitor asked (or a text reply they tapped) in the "Ask anything" panel. CSS: headings with no role. */
  lastQuestion(): Locator {
    return this.frame.locator('.askai__question').last()
  }

  /** A page step's reply the visitor tapped, in the "Ask anything" panel ("You chose: …"). */
  pickedReply(text: string): Locator {
    return this.frame.getByText(`You chose: ${text}`, { exact: true })
  }

  get messageInput(): Locator {
    return this.frame.getByPlaceholder('Type a message...', { exact: true })
  }

  /** The conversation — the widget's message log. */
  get messageLog(): Locator {
    return this.frame.getByRole('log', { name: 'Messages' })
  }

  /** The bubble shown while the agent writes its reply. */
  get typingBubble(): Locator {
    return this.frame.getByRole('status', { name: 'Agent is replying' })
  }

  /** Whether the message list has picked up a sideways scrollbar. */
  async scrollsSideways(): Promise<boolean> {
    return this.messageLog.evaluate((list) => list.scrollWidth > list.clientWidth)
  }

  /** The strip over the chat that says why something didn't go through. */
  get errorBanner(): Locator {
    return this.frame.getByRole('alert')
  }

  /** Bot and human-agent replies — the widget renders both the same way. */
  get agentMessages(): Locator {
    return this.messageLog.locator('.message.agent-message .message-bubble')
  }

  /** Picks a file for the message box, without sending it. */
  async chooseFile(file: FileToSend): Promise<void> {
    await step(`Customer picks ${file.name}`, async () => {
      await this.frame.locator('input[type="file"]').setInputFiles({ name: file.name, mimeType: file.mimeType, buffer: Buffer.from(file.content) })
    })
  }

  /** A file a reply carried, as its download link in the chat */
  attachment(filename: string): Locator {
    return this.messageLog.getByRole('link', { name: filename })
  }

  // Product cards, the product sheet, the cart bar, status cards and the email check
  // are the chat UI layer's: only a build with it (the enterprise suite) has them.

  /** The products the chat opens with, to pick from. */
  get openingProducts(): Locator {
    return this.frame.getByRole('radiogroup').getByRole('radio')
  }

  openingProduct(title: string): Locator {
    return this.openingProducts.filter({ hasText: title })
  }

  /** One of the products the Postcard style shows as a stack of photos. */
  stackedProduct(title: string): Locator {
    return this.openingProducts.and(this.frame.getByRole('radio', { name: title, exact: true }))
  }

  /** What is said beside that stack about the product on top. */
  get selectedStackedProduct(): Locator {
    return this.frame.locator('.cm-selected')
  }

  /** Whether the messages outgrew their list and only that list scrolls, not the panel around it too. */
  async onlyMessagesScroll(): Promise<boolean> {
    const listScrolls = await this.messageLog.evaluate((list) => list.scrollHeight > list.clientHeight)
    return listScrolls && await this.openingFits()
  }

  /** Whether all the empty chat shows is in view: nothing past a side, nothing to scroll to. */
  async openingFits(): Promise<boolean> {
    return this.frame.locator('.cm-panel__body').evaluate((body) =>
      body.scrollWidth <= body.clientWidth && body.scrollHeight <= body.clientHeight + 1)
  }

  /** The open chat's own size on the page, once it has stopped moving. */
  async windowSize(): Promise<{ width: number; height: number }> {
    return this.page.locator('#chattermate-container').evaluate((el) => {
      const { width, height } = (el as HTMLElement).getBoundingClientRect()
      return { width: Math.round(width), height: Math.round(height) }
    })
  }

  /** How much of a phone's screen the open chat takes, from the bottom: 1 is all of it. */
  async shareOfScreen(): Promise<number> {
    return this.page.evaluate(() => {
      const box = document.querySelector('#chattermate-container')!.getBoundingClientRect()
      return Math.round((window.innerHeight - box.top) / window.innerHeight * 100) / 100
    })
  }

  get selectedOpeningProducts(): Locator {
    return this.frame.getByRole('radiogroup').getByRole('radio', { checked: true })
  }

  /** The heading over them, which says why they are here. */
  openingHeading(text: string): Locator {
    return this.frame.getByRole('heading', { name: text })
  }

  /** Forgets the products the customer looked at before. */
  get clearViewedItems(): Locator {
    return this.frame.getByRole('button', { name: 'Clear viewed items' })
  }

  /** The customer adds something to the store's cart on the store itself, not in the chat. */
  async addToStoreCart(variantId: number): Promise<void> {
    await step('Customer adds to the store cart', async () => {
      const added = await this.page.evaluate((id) => fetch('/cart/add.js', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [{ id, quantity: 1 }] }),
      }).then((response) => response.ok), variantId)
      expect(added, 'the store took the item').toBe(true)
    })
  }

  /** The questions offered with the picked product, or about the store. */
  get openingQuestions(): Locator {
    return this.frame.getByRole('list', { name: 'Questions to ask' }).getByRole('button')
  }

  async askOpeningQuestion(question: string): Promise<void> {
    await step(`Customer taps "${question}"`, async () => {
      await this.openingQuestions.filter({ hasText: question }).click()
      await expect(this.customerMessages.last()).toContainText(question)
    })
  }

  /** The product named above the customer's own message about it. */
  askedAbout(title: string): Locator {
    return this.messageLog.locator('.message.user-message').last().getByText(title, { exact: true }).filter({ visible: true })
  }

  /** In a conversation: shows the store's products to pick from, or puts them away. */
  get productsButton(): Locator {
    return this.frame.getByRole('button', { name: /^(See|Hide) products$/ })
  }

  /** That row of products. */
  get productRow(): Locator {
    return this.frame.locator('.cm-shelf')
  }

  async pickProduct(title: string): Promise<void> {
    await step(`Customer picks ${title}`, async () => {
      if (await this.productRow.count() === 0) await this.productsButton.click()
      await this.productRow.getByRole('button', { name: title }).click()
      await expect(this.pickedProduct(title)).toBeVisible()
    })
  }

  /** Above the message box: the product just picked, to open, buy or ask about. */
  pickedProduct(title: string): Locator {
    return this.frame.locator('.cm-picked').and(this.frame.getByRole('region', { name: title }))
  }

  /** Whether the row holds more than it shows, and moves to show it. */
  async productRowScrolls(): Promise<boolean> {
    return this.productRow.locator('.cm-carousel__track').evaluate((track) => {
      track.scrollTo({ left: track.scrollWidth, behavior: 'instant' })
      return track.scrollLeft > 0
    })
  }

  /** In the message box: takes the product the next message is about off. */
  removeProduct(title: string): Locator {
    return this.frame.getByRole('button', { name: `Remove ${title}` })
  }

  /** The product a question was about, under its answer, to buy. */
  buyCard(title: string): Locator {
    return this.frame.getByRole('region', { name: title })
  }

  /** One product's card in the chat. */
  productCard(title: string): Locator {
    return this.frame.getByRole('group', { name: title })
  }

  /** A product card's way to its store page: a link. */
  viewProduct(title: string): Locator {
    return this.productCard(title).getByRole('link', { name: /View product/ })
  }

  async addToCart(title: string): Promise<void> {
    await step(`Customer adds ${title} to the cart`, async () => {
      await this.productCard(title).getByRole('button', { name: 'Add to cart' }).click()
    })
  }

  async viewCart(title: string): Promise<void> {
    await step('Customer goes to the cart', async () => {
      await this.productCard(title).getByRole('button', { name: 'View cart' }).click()
    })
  }

  /** The redesign's product sheet: choosing a product's options (a modal dialog in the panel). */
  productSheet(title: string): Locator {
    return this.frame.getByRole('dialog', { name: title })
  }

  async chooseOptions(title: string, picks: string[]): Promise<void> {
    await step(`Customer chooses ${picks.join(', ')} for ${title}`, async () => {
      await this.productCard(title).getByRole('button', { name: 'Choose options' }).click()
      for (const pick of picks) await this.productSheet(title).getByRole('button', { name: pick, exact: true }).click()
    })
  }

  /** A status card in the chat (the redesign), named by its title, e.g. "Order #1042". */
  statusCard(title: string): Locator {
    return this.frame.getByRole('region', { name: title })
  }

  /** Start a new chat from the header, confirming that it ends this one. */
  async startNewChat(): Promise<void> {
    await step('Customer starts a new chat', async () => {
      await this.frame.getByRole('button', { name: 'Start a new chat' }).first().click()
      // The messages go before the old connection does: a message sent right then lands in the old chat
      const reconnecting = this.page.waitForEvent('websocket')
      await this.frame.getByRole('button', { name: 'Start new chat' }).click()
      await expect(this.agentMessages).toHaveCount(0)
      await reconnecting
      await this.expectReady()
    })
  }

  /** The start state's "Browse the help center" row. */
  get helpCenterLink(): Locator {
    return this.frame.getByRole('link', { name: 'Browse the help center' })
  }

  /** The redesign's start state suggestions: their heading and rows. */
  get suggestions(): { heading: Locator; rows: Locator } {
    // The heading has no role of its own; it names the list (aria-labelledby)
    const list = this.frame.getByRole('list', { name: /Suggested for this page|Popular questions|Suggestions/ })
    return { heading: this.frame.getByText(/Suggested for this page|Popular questions/), rows: list.getByRole('button') }
  }

  /** The redesign's "Your conversations" screen. */
  get conversations(): Locator {
    return this.frame.getByRole('region', { name: 'Your conversations' })
  }

  /** A past conversation opened from "Your conversations", named by its title. */
  pastConversation(title: string): Locator {
    return this.frame.getByRole('region', { name: title })
  }

  async openConversations(): Promise<void> {
    await step('Customer opens their conversations', async () => {
      await this.frame.getByRole('button', { name: 'Your conversations' }).click()
    })
  }

  /** The redesign's email check card: confirm an email with a code sent to it. */
  get emailCheck(): Locator {
    return this.frame.getByRole('region', { name: 'Confirm your email' })
  }

  async askForEmailCode(address: string): Promise<void> {
    await step(`Customer asks for a code at ${address}`, async () => {
      await this.emailCheck.getByLabel('Email').fill(address)
      await this.emailCheck.getByRole('button', { name: 'Send code' }).click()
    })
  }

  async enterEmailCode(code: string): Promise<void> {
    await step(`Customer enters the code ${code}`, async () => {
      await this.emailCheck.getByLabel('Code').fill(code)
    })
  }

  /** The redesign's cart bar above the message box. */
  get cartBar(): Locator {
    return this.frame.getByRole('region', { name: 'Your cart' })
  }

  /** The count the store's own cart page shows. */
  get itemsInCart(): Locator {
    return this.page.getByLabel('Items in cart')
  }

  /** The buttons under the agent's answers, by name ("Copy answer"). */
  answerButtons(name: string): Locator {
    return this.frame.getByRole('button', { name })
  }

  lastAgentMessage(): Locator {
    return this.agentMessages.last()
  }

  /** The note a takeover adds: "<name> joined the conversation" */
  joinedNote(name: string): Locator {
    return this.messageLog.getByText(`${name} joined the conversation`, { exact: true })
  }

  /** The last person's reply as it reads on screen, one entry per line */
  async lastAgentMessageLines(): Promise<string[]> {
    const text = await this.lastAgentMessage().innerText()
    return text.split('\n').map((line) => line.trim()).filter(Boolean)
  }

  /** The "Edited" mark under a person's reply they changed after sending */
  get editedMarks(): Locator {
    return this.messageLog.getByText('Edited', { exact: true })
  }

  get customerMessages(): Locator {
    return this.messageLog.locator('.message.user-message .message-bubble')
  }

  /** The line under the agent's name: who replies and how soon ("Replies instantly", "Offline · ..."). */
  get headerStatus(): Locator {
    // A status line, not a control: it has no role or name of its own
    return this.frame.locator('.cm-status__text')
  }

  /** The agent's name in the chat header. */
  get agentName(): Locator {
    return this.frame.locator('.header-info h3')
  }

  /** The header's TEST pill, on a test workspace's widget. */
  get testWorkspacePill(): Locator {
    return this.agentName.getByTitle('Test workspace')
  }

  /** The launcher's TEST tag, on a test workspace's widget. */
  get launcherTestTag(): Locator {
    // Hidden from screen readers (the header says it in full), so it has no role or name
    return this.launcher.locator('.cm-test-tag')
  }

  /** The agent's welcome message, shown when the chat opens. */
  get welcomeMessage(): Locator {
    return this.frame.locator('.cm-welcome-block .message-bubble')
  }

  /** The "Powered by ChatterMate" link, shown on every plan. */
  get poweredBy(): Locator {
    return this.frame.getByRole('link', { name: 'Powered by ChatterMate' })
  }

  // -- in another language: the helpers above find things by their English words --

  /** The chat inside the frame, carrying the widget's lang= and dir=. CSS: the panel's root has no role of its own. */
  get chatPanel(): Locator {
    return this.frame.locator('.chat-container')
  }

  /** The message box, by the placeholder it shows in the widget's language. */
  messageBoxIn(placeholder: string): Locator {
    return this.frame.getByPlaceholder(placeholder, { exact: true })
  }

  /** The footer credit in the widget's language ("Propulsé par ChatterMate"). */
  poweredByIn(name: string): Locator {
    return this.frame.getByRole('link', { name })
  }

  /** The customer's bubbles, whatever the message log is called in the widget's language. */
  get customerMessagesIn(): Locator {
    return this.frame.getByRole('log').first().locator('.message.user-message .message-bubble')
  }

  /** Opens a widget shown in another language: ready once its message box takes text. */
  async openIn(placeholder: string): Promise<void> {
    await step('Customer opens the chat', async () => {
      await this.launcher.click()
      await expect(this.messageBoxIn(placeholder)).toBeEditable()
    })
  }

  /** Sends `text` through a widget shown in another language. */
  async sendIn(placeholder: string, text: string): Promise<void> {
    await step(`Customer sends "${text}"`, async () => {
      await this.messageBoxIn(placeholder).fill(text)
      await this.messageBoxIn(placeholder).press('Enter')
      await expect(this.customerMessagesIn.last()).toHaveText(text)
    })
  }

  /** The AI handing the chat to the team: "Connecting you to the team", or "Our team will get back to you" when nobody is online. */
  get handoverCard(): Locator {
    return this.messageLog.getByRole('status').filter({ hasText: /Connecting you to the team|Our team will get back to you/ })
  }

  get contactForm(): Locator {
    return this.frame.locator('.form-message').filter({ hasText: 'Before we connect you to a teammate' })
  }

  get ratingThanks(): Locator {
    return this.frame.getByText('Thank you for your rating!')
  }

  /** The card asking the visitor before the site runs an action, named after the action. */
  actionConfirm(label: string): Locator {
    return this.frame.getByRole('group', { name: label })
  }

  /** A link in the card's own text ("I accept the [terms](…)"). */
  actionConfirmLink(label: string, name: string): Locator {
    return this.actionConfirm(label).getByRole('link', { name })
  }

  /** The card's buttons say what happens ("Send an invoice", "Change to GBP"); the first one goes ahead. */
  async approveAction(label: string): Promise<void> {
    await step(`Customer approves "${label}"`, async () => {
      await this.actionConfirm(label).getByRole('button').first().click()
    })
  }

  /** "Not now", or "Keep <current value>" when the action would overwrite something. */
  async declineAction(label: string, button = 'Not now'): Promise<void> {
    await step(`Customer says no to "${label}"`, async () => {
      await this.actionConfirm(label).getByRole('button', { name: button }).click()
    })
  }

  /** The chat's line about what an action did: "Set default currency: USD → GBP", "Kept USD". */
  actionReceipt(text: string): Locator {
    return this.frame.getByRole('status').filter({ hasText: text })
  }

  /** What the site's own app shows (services/customer-site HOST_ACTIONS_SCRIPT). */
  get appStatus(): Locator {
    return this.page.getByRole('status', { name: 'App status' })
  }

  get appActionRuns(): Locator {
    return this.page.getByLabel('Action runs')
  }

  get appCurrency(): Locator {
    return this.page.getByLabel('Currency')
  }

  /** Shown under the message box when it looks like a password or key. */
  get secretWarning(): Locator {
    return this.frame.getByRole('alert').filter({ hasText: "Please don't paste passwords or keys here." })
  }

  get sendButton(): Locator {
    return this.frame.getByRole('button', { name: 'Send message' })
  }

  /** The message box's one button: "Send message", or "Stop" while a reply types out. */
  get composerButton(): Locator {
    return this.frame.getByRole('button', { name: /^(Send message|Stop)$/ })
  }

  /** A reply chip under a message the site showed (ChatterMate.prompt). */
  replyChip(text: string): Locator {
    return this.frame.getByRole('button', { name: text, exact: true })
  }

  /** The journey's plan, pinned to the top of the chat: its name, the step the visitor is on, "1 of 3". */
  get journeyProgress(): Locator {
    return this.frame.getByRole('region', { name: /^Guide: / })
  }

  /** Folded by default; its steps, Skip and End show once opened. */
  async openJourneyPlan(): Promise<void> {
    const toggle = this.journeyProgress.getByRole('button', { expanded: false })
    if (await toggle.count()) await toggle.click()
  }

  async skipJourneyStep(): Promise<void> {
    await step('Customer skips the step', async () => {
      await this.openJourneyPlan()
      await this.journeyProgress.getByRole('button', { name: 'Skip this step' }).click()
    })
  }

  async endJourney(): Promise<void> {
    await step('Customer ends the guide', async () => {
      await this.openJourneyPlan()
      await this.journeyProgress.getByRole('button', { name: 'End guide' }).click()
    })
  }

  /**
   * The site's own code reporting something the user did: ChatterMate.notify(event).
   * With { reply: true, data } the site asks the agent to reply now. Several events
   * are sent in one go, as the site's code would send them back to back.
   */
  async siteReports(event: string | string[], options?: { reply?: boolean; data?: Record<string, unknown> }): Promise<void> {
    const events = Array.isArray(event) ? event : [event]
    await step(`The site reports ${events.map((e) => `"${e}"`).join(', ')}`, async () => {
      await this.page.evaluate(([names, opts]) => {
        const api = (window as unknown as { ChatterMate: { notify: (e: string, o?: unknown) => void } }).ChatterMate
        for (const name of names) api.notify(name, opts)
      }, [events, options] as const)
    })
  }

  async typeOnly(text: string): Promise<void> {
    await this.messageInput.fill(text)
  }

  get ratingPrompt(): Locator {
    return this.frame.getByText(/Rate the chat session/)
  }
}
