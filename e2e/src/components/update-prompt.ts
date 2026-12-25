import type { Locator, Page } from '@playwright/test'
import { step } from '../support/step'

/** The toasts around a new release: the offer to reload, and the progress after it. */
export class UpdatePrompt {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  /** "A new version of ChatterMate is available" */
  get offer(): Locator {
    return this.toast('A new version of ChatterMate is available')
  }

  /** Shown from Reload until the page comes back. */
  get progress(): Locator {
    return this.toast('Updating ChatterMate')
  }

  reload(): Promise<void> {
    return step('Clicks Reload in the update prompt', () =>
      this.offer.getByRole('button', { name: 'Reload' }).click())
  }

  private toast(text: string): Locator {
    // why CSS: sonner's toasts have no name of their own
    return this.page.locator('[data-sonner-toast]').filter({ hasText: text })
  }
}
