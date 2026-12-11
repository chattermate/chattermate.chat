import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** The agent editor's MCP Tools tab: the connectors this agent can use. */
export class AgentMcpToolsTab {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async open(agentId: string): Promise<void> {
    await this.page.goto(`/ai-agents?agent=${agentId}&tab=mcp-tools`)
    await expect(this.page.getByRole('heading', { name: 'MCP Tools', exact: true })).toBeVisible()
  }

  /** One connector's card. */
  connector(name: string): Locator {
    return this.page.getByRole('group', { name, exact: true })
  }

  /** The connector's on/off switch. */
  switchFor(name: string): Locator {
    return this.connector(name).getByRole('switch')
  }

  async turn(name: string, to: 'on' | 'off'): Promise<void> {
    await step(`Turn ${name} ${to}`, async () => {
      await this.connector(name).getByRole('switch', { name: `Turn ${name} ${to}`, exact: true }).click()
    })
  }
}
