import { test, expect, createWorkflow, WorkflowBuilder } from '@e2e'

// The builder is a full-screen overlay; on narrow screens the node list
// becomes a drawer and node types are added by tap (touch has no drag-and-drop).

const SIZES = [
  { name: 'phone', width: 375, height: 812 },
  { name: 'tablet', width: 768, height: 1024 },
]

test.describe('workflow builder layout', () => {
  for (const size of SIZES) {
    test(`the builder fits a ${size.name}: every action stays on screen and Nodes adds a step by tap @workflows`, async ({ agent, adminApi, page }) => {
      await createWorkflow(adminApi, agent.id)
      await page.setViewportSize({ width: size.width, height: size.height })
      const builder = new WorkflowBuilder(page)
      await builder.open(agent.id)

      for (const action of ['Close', 'Publish', 'Save'] as const) {
        await expect(builder.action(action)).toBeInViewport({ ratio: 1 })
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)

      await expect(builder.nodeTypes).toBeHidden()
      await builder.addNodeByTap('Message')
      await expect(builder.node('Message')).toBeInViewport()
    })
  }
})
