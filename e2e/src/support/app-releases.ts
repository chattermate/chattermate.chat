import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { setTimeout } from 'node:timers/promises'
import type { Page } from '@playwright/test'
import { env } from '../env'
import { step } from './step'

const RELEASE_ATTRIBUTE = 'data-e2e-release'
// Answered by the app's service worker, so an open request keeps that worker busy
const HELD_REQUEST = '/config.js?e2e-held'
// Entries of the worker's precache list, e.g. {"revision":null,"url":"assets/x.js"}
const PRECACHED_INDEX = /("revision":"\w+)(","url":"index\.html")/
const PRECACHED_OTHERS = /\{"revision":(?:null|"\w+"),"url":"(?!index\.html")[^"]+"\},?/g

/**
 * Deploys of the dashboard, as one browser sees them. The stack serves a single
 * build, so this puts a small server in front of it: each release is that build
 * with its own service worker script, and its number stamped on index.html. The
 * worker precaches only that page: the other files are the same in each release,
 * and fetching them one by one takes a minute on a busy machine. A real server,
 * because the browser's check for a new service worker does not go through
 * Playwright's routes.
 */
export class AppReleases {
  private live = 1
  private installMs = 0
  private held: Promise<void> = Promise.resolve()
  private onHeldRequest: () => void = () => {}
  private installStarted: Promise<void> = Promise.resolve()
  private onInstall: () => void = () => {}
  private server: Server | null = null
  private loads: string[] = []
  letGo: () => void = () => {}
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async start(): Promise<void> {
    const server = createServer((request, response) => {
      this.answer(request, response).catch((error: unknown) => {
        if (!response.destroyed) response.writeHead(502).end(String(error))
      })
    })
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
    this.server = server
    // Reported by each page itself, so one that is reloaded at once still counts
    await this.page.exposeFunction('__e2ePageLoaded', (release: string) => { this.loads.push(release) })
    await this.page.addInitScript((attribute) => {
      document.addEventListener('DOMContentLoaded', () => {
        const report = (window as unknown as { __e2ePageLoaded: (release: string) => void }).__e2ePageLoaded
        report(document.documentElement.getAttribute(attribute) ?? 'unstamped')
      })
    }, RELEASE_ATTRIBUTE)
  }

  async stop(): Promise<void> {
    this.letGo()
    this.server?.closeAllConnections()
    await new Promise((resolve) => this.server?.close(resolve))
  }

  /** The release behind each page load since the app was opened, in order. */
  loadedSinceOpening(): string[] {
    return [...this.loads]
  }

  /** Opens the sign-in page as a returning user: the installed app worker serves it. */
  openInstalled(): Promise<void> {
    return step('Opens the dashboard with the app installed', async () => {
      await this.page.goto(`${this.url}/login`)
      await this.page.evaluate(() => navigator.serviceWorker.ready.then(() => undefined))
      await this.page.reload()
      this.loads = []
    })
  }

  /** `installMs`: how long a browser takes to download the release. */
  deploy(release: number, { installMs = 0 } = {}): Promise<void> {
    return step(`Release ${release} is deployed`, async () => {
      this.live = release
      this.installMs = installMs
      this.installStarted = new Promise((resolve) => { this.onInstall = resolve })
    })
  }

  /** The browser's own periodic check for a new service worker. */
  browserChecks(): Promise<void> {
    return step('The browser checks for a new release', () =>
      this.page.evaluate(async () => {
        await (await navigator.serviceWorker.ready).update()
      }))
  }

  /**
   * Resolves while the live release is still installing. The check itself isn't
   * awaited: it queues behind one the browser may have started on its own.
   */
  browserStartsInstalling(): Promise<void> {
    return step('The browser starts installing the new release', async () => {
      await this.page.evaluate(() => {
        void navigator.serviceWorker.ready.then((registration) => registration.update()).catch(() => undefined)
      })
      await this.installStarted
    })
  }

  /** Leaves the worker in charge with a request it cannot finish, until `letGo()`. */
  keepWorkerBusy(): Promise<void> {
    return step('The current worker is busy with a request', async () => {
      this.held = new Promise((resolve) => { this.letGo = resolve })
      const arrived = new Promise<void>((resolve) => { this.onHeldRequest = resolve })
      await this.page.evaluate((url) => { void fetch(url).catch(() => undefined) }, HELD_REQUEST)
      await arrived
    })
  }

  private get url(): string {
    return `http://127.0.0.1:${(this.server?.address() as AddressInfo).port}`
  }

  private async answer(request: IncomingMessage, response: ServerResponse): Promise<void> {
    const path = request.url ?? '/'
    if (path === HELD_REQUEST) {
      this.onHeldRequest()
      await this.held
    }
    // Only the worker's precache asks for index.html by name
    if (path.startsWith('/index.html')) {
      this.onInstall()
      await setTimeout(this.installMs)
    }
    const upstream = await fetch(`${path.startsWith('/api/') ? env.backendUrl : env.frontendUrl}${path}`)
    const type = upstream.headers.get('content-type') ?? 'application/octet-stream'
    const body = Buffer.from(await upstream.arrayBuffer())
    // The page may have gone while the request was held
    if (response.destroyed) return
    const answer = /html|javascript/.test(type) ? this.stamp(path, body.toString()) : body
    response.writeHead(upstream.status, { 'content-type': type, 'cache-control': 'no-cache' })
    response.end(answer)
  }

  private stamp(path: string, body: string): string {
    if (path === '/sw.js') return body.replace(PRECACHED_OTHERS, '').replace(PRECACHED_INDEX, `$1-${this.live}$2`)
    // API calls come back through this server, which is their own origin here
    if (path.startsWith('/config.js')) return body.replaceAll(env.backendUrl, this.url)
    return body.replace('<html', `<html ${RELEASE_ATTRIBUTE}="${this.live}"`)
  }
}
