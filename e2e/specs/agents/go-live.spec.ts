import { test, expect, AgentsPage, WidgetInstallPage } from '@e2e'

// Installing the chat is how an agent goes live, so the install code is never
// more than a click away: its own tab beside Test & Preview, a button in the
// agent's header, and a pointer from Chat Customization.

test('the install code is a click away from the agent header and from Chat Customization @agents @widget', async ({ page, agent }) => {
  const agents = new AgentsPage(page)
  const install = new WidgetInstallPage(page)
  await agents.openAgent(agent.id)

  await install.goLiveButton.click()
  await expect(install.heading).toBeVisible()
  // Already there: the header stops offering it
  await expect(install.goLiveButton).toBeHidden()

  await agents.openTab('Chat Customization')
  await expect(install.goLiveButton).toBeVisible()
  await install.installCodeHint.click()
  await expect(install.heading).toBeVisible()
})
