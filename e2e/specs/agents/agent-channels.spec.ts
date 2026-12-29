import { test, expect, AgentsPage, channels } from '@e2e'

// The agent list says where each agent answers: the website chat, and every
// messaging channel routed to it.

test('the agent list shows the channels an agent is connected to @agents @channels', async ({ page, agent, adminApi, request }) => {
  const agents = new AgentsPage(page)
  await agents.goto()
  const card = agents.agentCard(agent.name)
  await expect(card.getByText('Web chat', { exact: true })).toBeVisible()
  await expect(card.getByText('Telegram', { exact: true })).toBeHidden()

  await channels.Telegram({ api: adminApi, request, agentId: agent.id })
  await page.reload()

  await expect(card.getByText('Telegram', { exact: true })).toBeVisible()
  await expect(card.getByText('Web chat', { exact: true })).toBeVisible()
})
