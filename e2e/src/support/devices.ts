import { devices, type Page } from '@playwright/test'

// A browser engine can't change inside a describe (it needs another worker),
// so only the device's screen, touch and user agent are taken
const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['Pixel 7']

/**
 * An Android phone, for the dashboard journeys that differ there:
 * `test.use(ON_A_PHONE)` in a spec. Runs in the default project, so on every PR.
 */
export const ON_A_PHONE = { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch }

/**
 * Whether the dashboard takes this browser for a phone or tablet: the media
 * query of isTouchDevice (frontend/src/utils/metaSignupHandoff.ts).
 */
export async function isTouchScreen(page: Page): Promise<boolean> {
  return page.evaluate(() => window.matchMedia('(hover: none) and (pointer: coarse)').matches)
}
