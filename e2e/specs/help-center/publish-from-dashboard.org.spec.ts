import { test, expect, enableHelpCenter, FaqPage, unpublishHelpCenter } from '@e2e'

// Org-wide (the help center is on or off for the whole org), so it runs in the
// serial `org` project. Until it is published the public site is not found, so
// the dashboard offers to publish it instead of linking to a missing page.

// Other org specs expect it on: put it back even when this test fails part way
test.afterEach(async ({ adminApi }) => { await enableHelpCenter(adminApi) })

test('an unpublished help center offers Publish, not a link that is not found, and publishing puts it live @help-center', async ({ adminApi, anonymousPage, page }) => {
  const site = await unpublishHelpCenter(adminApi)
  expect((await anonymousPage.request.get(site)).status()).toBe(404)

  const faq = new FaqPage(page)
  await faq.goto()
  await expect(faq.notPublicYet).toBeVisible()
  await expect(faq.viewPublicSite).toHaveCount(0)

  await faq.publish()
  await expect(faq.viewPublicSite).toHaveAttribute('href', site)
  await expect(faq.notPublicYet).toHaveCount(0)
  await expect.poll(async () => (await anonymousPage.request.get(site)).status()).toBe(200)
})
