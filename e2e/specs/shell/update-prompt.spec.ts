import { test, expect, expectUnchanged } from '@e2e'

// The app's service worker holds the installed build; the suite otherwise blocks it.
test.use({ channel: 'chromium', serviceWorkers: 'allow' })

// Longer than the 4 s after which the page used to reload whatever the worker's state
const PAST_OLD_RELOAD_TIMER_MS = 6_000
// The install outlasts that timer too
const NEWEST_INSTALLED = { timeout: PAST_OLD_RELOAD_TIMER_MS + 10_000 }

test.describe('a new release while the dashboard is open', () => {
  test.beforeEach(async ({ appReleases, updatePrompt }) => {
    await appReleases.openInstalled()
    await appReleases.deploy(2)
    await appReleases.browserChecks()
    await expect(updatePrompt.offer).toBeVisible()
  })

  test('Reload skips a release that is already out of date, waiting for the newest to install @shell', async ({ appReleases, updatePrompt }) => {
    await appReleases.deploy(3, { installMs: PAST_OLD_RELOAD_TIMER_MS })
    await appReleases.browserStartsInstalling()
    await updatePrompt.reload()

    // One reload, straight to the newest, and nothing left to offer
    await expect.poll(() => appReleases.loadedSinceOpening(), NEWEST_INSTALLED).toEqual(['3'])
    await expectUnchanged('the update prompt', () => updatePrompt.offer.count())
    await expect(updatePrompt.offer).toBeHidden()
  })

  test('Reload waits for a busy worker instead of bringing the old release back @shell', async ({ appReleases, updatePrompt }) => {
    await appReleases.keepWorkerBusy()
    await updatePrompt.reload()

    await expect(updatePrompt.progress).toBeVisible()
    await expect(updatePrompt.offer).toBeHidden()
    await expectUnchanged('the page', async () => appReleases.loadedSinceOpening(), PAST_OLD_RELOAD_TIMER_MS)

    appReleases.letGo()
    await expect.poll(() => appReleases.loadedSinceOpening()).toEqual(['2'])
    await expect(updatePrompt.offer).toBeHidden()
  })
})
