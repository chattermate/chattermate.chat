import { test, expect } from '@e2e'

// Issue #543: a chat the team takes off the AI with "Hand to my team" waits
// for whoever picks it up, so the visitor is asked how to reach them, as with
// every other handover.

test.describe('hand to my team', () => {
  test("the visitor is asked for the contact details we lack, and the team sees them @handover", async ({ agent, widget, inbox, llm }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Let me look into that.'))
    await widget.embed()
    await widget.open()
    await widget.send('Where is my order?')
    await expect(widget.lastAnswer()).toContainText('Let me look into that.')

    await inbox.goto()
    await inbox.openViewFor('AI handling now', widget.customer.name)
    await inbox.conversation(widget.customer.name).click()
    await inbox.handToTeam()

    await widget.shareContactDetails()
    await inbox.detailsToggle.click()
    await expect(inbox.details).toContainText(widget.customer.email)
  })
})
