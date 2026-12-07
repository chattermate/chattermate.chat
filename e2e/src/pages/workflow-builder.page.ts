import { expect, type Locator, type Page } from '@playwright/test'
import { step } from '../support/step'

/** The agent editor's Workflow Builder tab and the full-screen builder it opens. */
export class WorkflowBuilder {
  readonly page: Page

  constructor(page: Page) {
    this.page = page
  }

  async open(agentId: string): Promise<void> {
    await step('Open the workflow builder', async () => {
      await this.page.goto(`/ai-agents?agent=${agentId}&tab=workflow-builder`)
      await this.page.getByRole('button', { name: 'Open Builder' }).click()
      await expect(this.page.getByRole('button', { name: 'Save', exact: true })).toBeVisible()
    })
  }

  /** A node on the canvas, by its name. */
  node(name: string): Locator {
    // Vue Flow's nodes have no role or accessible name of their own
    return this.page.locator('.vue-flow__node').filter({ hasText: name })
  }

  async selectNode(name: string): Promise<void> {
    await this.node(name).click()
    await expect(this.page.getByRole('textbox', { name: 'Node Name' })).toHaveValue(name)
  }

  /** The handover node's team picker. */
  get team(): Locator {
    return this.page.getByRole('combobox', { name: 'Team' })
  }

  async chooseTeam(workflowId: string, teamName: string): Promise<void> {
    await step(`Hand the node over to ${teamName}`, async () => {
      await this.team.selectOption({ label: teamName })
      const groupId = await this.team.inputValue()
      // The panel writes the node to the builder's local copy on a short delay,
      // and Save sends that copy: wait for it, or Save can beat the change
      await this.page.waitForFunction(
        ([key, id]) => (localStorage.getItem(key) ?? '').includes(id),
        [`workflow_info_${workflowId}`, groupId],
      )
    })
  }

  async save(): Promise<void> {
    await step('Save the workflow', async () => {
      await this.page.getByRole('button', { name: 'Save', exact: true }).click()
      await expect(this.page.getByText('Workflow saved successfully')).toBeVisible()
    })
  }

  /** The builder's header: name, status and the Nodes, Close, Publish and Save actions. */
  get header(): Locator {
    return this.page.locator('.builder-header')
  }

  /** A header action by its name; on phones the label is hidden and the name stays. */
  action(name: 'Node types' | 'Close' | 'Publish' | 'Unpublish' | 'Save'): Locator {
    return this.header.getByRole('button', { name, exact: true })
  }

  /** The node type list: a sidebar on wide screens, a drawer on narrow ones. */
  get nodeTypes(): Locator {
    return this.page.locator('#workflow-node-types')
  }

  /** Narrow screens: open the drawer and tap a node type to add it. */
  async addNodeByTap(label: string): Promise<void> {
    await step(`Add a ${label} node from the drawer`, async () => {
      await this.action('Node types').click()
      await this.nodeTypes.getByText(label, { exact: true }).click()
      await expect(this.nodeTypes).toBeHidden()
    })
  }
}
