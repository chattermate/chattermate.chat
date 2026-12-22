import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

export type SsoProvider = 'Google' | 'Microsoft'

/** The directory personal Microsoft accounts (outlook.com, hotmail.com, …) sign in from. */
export const MICROSOFT_PERSONAL_DIRECTORY = '9188040d-6c67-4c5b-b112-36a304b66dad'

/** Who someone is at the provider: what its ID token will say. */
export interface ProviderAccount {
  email: string
  name?: string
  /** The provider's id for the account. Defaults to one derived from `email`, so the same address is the same account. */
  accountId?: string
  /** Google: whether it verified the address (default true). */
  emailVerified?: boolean
  /** Google: the Workspace domain the account belongs to (`hd`); none for a consumer account. */
  workspaceDomain?: string
  /** Microsoft: 'personal' for a personal account, otherwise a work directory id (default: one fixed work directory). */
  directory?: 'personal' | string
  /** Microsoft: the address's domain is one Microsoft has verified for that directory (`xms_edov`). */
  domainVerified?: boolean
}

/** The provider's own sign-in page (services/fake-sso), where the browser lands after "Continue with …". */
export class ProviderSignIn {
  readonly page: Page
  readonly provider: SsoProvider

  constructor(page: Page, provider: SsoProvider) {
    this.page = page
    this.provider = provider
  }

  async waitUntilShown(): Promise<void> {
    const title = this.provider === 'Google' ? 'Sign in with Google' : 'Sign in to Microsoft'
    await expect(this.page.getByRole('heading', { name: title })).toBeVisible()
  }

  /** The account the page starts on: the address a sign-in hinted, if any. */
  get account(): Locator {
    return this.page.getByLabel('Email', { exact: true })
  }

  async signInAs(account: ProviderAccount): Promise<void> {
    await step(`Sign in to ${this.provider} as ${account.email || 'an account without an email'}`, async () => {
      const field = (label: string) => this.page.getByLabel(label, { exact: true })
      await field('Email').fill(account.email)
      await field('Name').fill(account.name ?? '')
      await field('Account ID').fill(account.accountId ?? '')
      if (this.provider === 'Google') {
        await field('Email verified').setChecked(account.emailVerified ?? true)
        await field('Workspace domain').fill(account.workspaceDomain ?? '')
      } else {
        const directory = account.directory === 'personal' ? MICROSOFT_PERSONAL_DIRECTORY : account.directory
        await field('Directory').fill(directory ?? '')
        await field('Domain verified by Microsoft').setChecked(account.domainVerified ?? false)
      }
      await this.page.getByRole('button', { name: 'Continue', exact: true }).click()
    })
  }

  /**
   * Signs in and returns the link the provider sent the browser back on (the
   * backend's callback, with the one-time code), as someone could copy it.
   */
  async signInKeepingReturnLink(account: ProviderAccount): Promise<string> {
    const callback = this.page.waitForRequest((request) => /\/sso\/[a-z]+\/callback\?/.test(request.url()))
    await this.signInAs(account)
    return (await callback).url()
  }

  /** Backs out at the provider, which sends the browser back with an error. */
  async cancel(): Promise<void> {
    await step(`Cancel at ${this.provider}`, async () => {
      await this.page.getByRole('button', { name: 'Cancel', exact: true }).click()
    })
  }
}

/**
 * Microsoft's page where an admin of a directory approves an app for everyone
 * in it (the admin-consent link), as services/fake-sso plays it.
 */
export class MicrosoftAdminConsent {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async open(link: string): Promise<void> {
    await step('Open the approval link as the Microsoft directory admin', async () => {
      await this.page.goto(link)
      await expect(this.page.getByRole('heading', { name: 'Permissions requested' })).toBeVisible()
    })
  }

  async approve(): Promise<void> {
    await step('Accept at Microsoft', async () => {
      await this.page.getByRole('button', { name: 'Accept', exact: true }).click()
    })
  }

  async decline(): Promise<void> {
    await step('Cancel at Microsoft', async () => {
      await this.page.getByRole('button', { name: 'Cancel', exact: true }).click()
    })
  }
}
