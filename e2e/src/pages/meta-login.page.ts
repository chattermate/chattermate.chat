import { expect, type BrowserContext, type Locator, type Page } from '@playwright/test'
import { env } from '../env'
import { step } from '../support/step'

/**
 * Meta's login window, which a one-click connect opens as a popup: here the
 * fake Facebook dialog (fake-externals `facebook`), whose Continue sends it
 * back to ChatterMate with a code for a new number.
 */
export class MetaLoginWindow {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async waitUntilShown(): Promise<void> {
    // A WhatsApp number for Embedded Signup, a Facebook Page for Messenger's login
    await expect(this.page.getByRole('heading', { name: /^Connect your (WhatsApp number|Facebook Page) to ChatterMate$/ })).toBeVisible()
  }

  /** Finish in Meta's window: it goes back to ChatterMate's callback page. */
  async continue(): Promise<void> {
    await step("Continue in Meta's window", async () => {
      await this.page.getByRole('link', { name: 'Continue' }).click()
    })
  }

  /**
   * Back on Meta's last page instead of its "Continue to feature setup": a
   * phone's tab with nothing to go back to closes, sending nothing back.
   */
  async closeWithoutContinuing(): Promise<void> {
    await step("Back out of Meta's window without continuing", async () => {
      await this.page.close()
    })
  }

  /** What the callback page says when it couldn't close itself: how the server's finish went. */
  callbackSays(): Locator {
    return this.page.getByRole('status')
  }

  /** The callback page's way back, shown when it couldn't close itself. */
  backToChatterMate(): Locator {
    return this.page.getByRole('link', { name: 'Back to ChatterMate' })
  }

  /**
   * Meta's window as a tab of its own, as a phone hands Facebook one: not
   * opened by the dashboard, so the callback page can't close it and offers
   * the way back instead. The popup is closed.
   */
  async asOwnTab(): Promise<MetaLoginWindow> {
    return step("Meta's window in a tab of its own", async () => {
      const tab = await this.page.context().newPage()
      await tab.goto(this.page.url())
      await this.page.close()
      const own = new MetaLoginWindow(tab)
      await own.waitUntilShown()
      return own
    })
  }

  /** Back to the dashboard from the callback page, in this same tab. */
  async goBackToChatterMate(): Promise<Page> {
    return step('Back to ChatterMate', async () => {
      await this.backToChatterMate().click()
      await expect(this.page).toHaveURL(/\/settings\/integrations/)
      return this.page
    })
  }
}

/**
 * From now on Meta's window is cut off from the page that opened it, as
 * Facebook's pages do on some phones: Cross-Origin-Opener-Policy puts it in a
 * browsing context group of its own, so it has no opener to post back to and
 * the dashboard sees it as closed. Only this test's browser is affected.
 */
export async function cutOffMetaLogin(context: BrowserContext): Promise<void> {
  await context.addCookies([{ name: 'e2e_meta_cut_off', value: '1', url: env.fakeExternalsUrl }])
}

/**
 * From now on the person picks these in Meta's window, rather than setting up
 * something new: an existing number and its WhatsApp Business Account
 * (`[number, waba]`), or a Page. Only this test's browser is affected.
 */
export async function pickInMeta(context: BrowserContext, nodes: string[]): Promise<void> {
  await context.addCookies([{ name: 'e2e_meta_owns', value: encodeURIComponent(nodes.join(',')), url: env.fakeExternalsUrl }])
}

/**
 * From now on the number set up in Meta's window is one linked from the
 * WhatsApp Business app on the owner's phone, as Meta's coexistence flow
 * does, rather than a new number. Only this test's browser is affected.
 */
export async function linkFromBusinessAppInMeta(context: BrowserContext): Promise<void> {
  await context.addCookies([{ name: 'e2e_meta_on_business_app', value: '1', url: env.fakeExternalsUrl }])
}
