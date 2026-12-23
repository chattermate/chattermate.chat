import { devices, type Locator, type Page } from '@playwright/test'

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

/**
 * The phone puts the app in the background (another app in front) and then
 * brings it back: the page is hidden, then shown again. A headless browser
 * never hides a page itself, so its visibility is set as a phone sets it.
 */
export async function backFromAnotherApp(page: Page): Promise<void> {
  const show = (state: 'hidden' | 'visible') => page.evaluate((visibility) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility })
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => visibility === 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  }, state)
  await show('hidden')
  await show('visible')
}

/** Swipes a toast up off the top of the screen, as a phone puts one away. */
export async function swipeAway(page: Page, toast: Locator): Promise<void> {
  const box = await toast.boundingBox()
  if (!box) throw new Error('The toast to swipe away is not on screen')
  const touchscreen = await page.context().newCDPSession(page)
  const x = box.x + box.width / 2
  const from = box.y + box.height / 2
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', y: number) => touchscreen.send('Input.dispatchTouchEvent', {
    type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }],
  })
  await touch('touchStart', from)
  for (let step = 1; step <= 10; step++) await touch('touchMove', from - step * 15)
  await touch('touchEnd', from - 150)
  await touchscreen.detach()
}
