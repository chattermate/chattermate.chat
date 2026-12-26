import { test, expect, FaqPage } from '@e2e'

test('an author previews an article as its page will show it, before saving it @help-center', async ({ page }) => {
  const faq = new FaqPage(page)
  await faq.goto()
  await faq.startArticle('Where is the serial number?')
  await faq.answer.fill('It is **under** the lid.\n\n<iframe title="typed" src="https://evil.example/"></iframe>')
  await faq.openPreview()
  await expect(faq.preview).toContainText('It is under the lid.')
  await expect(faq.preview.getByTitle('typed')).toHaveCount(0)
})
