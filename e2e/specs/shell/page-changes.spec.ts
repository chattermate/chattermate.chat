import { test, expect, apiReadsDuring } from '@e2e'

// The badges and the bell are the same on every page. Fetching them again on
// each page change made a quick click through the menu run into the server's
// request limit, and pages failed to load.
const SAME_ON_EVERY_PAGE = ['/chats/counts', '/tickets/counts', '/notifications/unread-count', '/notifications']
const PAGES = ['People', 'Knowledge', 'Help center', 'People', 'Knowledge', 'Analytics']

test.describe('moving between dashboard pages', () => {
  test('clicking through the menu reuses the badges and the bell instead of asking for them on every page @shell', async ({ page, dashboard, sidebar }) => {
    await dashboard.goto('/analytics')
    await expect(sidebar.link('People')).toBeVisible()

    const reads = await apiReadsDuring(page, async () => {
      for (const name of PAGES) {
        await sidebar.link(name).click()
        await expect(dashboard.currentPageCrumb).toHaveText(name)
      }
    })

    for (const path of SAME_ON_EVERY_PAGE) {
      // One is allowed: the counts refresh themselves on a timer
      expect(reads.filter((read) => read === path).length, path).toBeLessThanOrEqual(1)
    }
  })
})
