import { test, expect, chatsWithAgent, AI_REPLY } from '@e2e'

// Issue #543: a chat the team takes off the AI with "Hand to my team" waits
// for whoever picks it up, so the visitor is asked how to reach them, as with
// every other handover.

test.describe('hand to my team', () => {
  test("the visitor is asked for the contact details we lack, and the team sees them @handover", async ({ agent, widget, inbox, llm, adminApi }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Let me look into that.'))
    await widget.embed()
    await widget.open()
    await widget.send('Where is my order?')
    await expect(widget.lastAgentMessage()).toHaveText('Let me look into that.', AI_REPLY)

    // Nameless until they say: open the chat itself, not a search by name
    const [chat] = await chatsWithAgent(adminApi, agent.id)
    await inbox.goto(`/conversations?session=${chat.session_id}`)
    await inbox.handToTeam()

    await widget.shareContactDetails()
    await inbox.goto(`/conversations?session=${chat.session_id}`)
    await inbox.detailsToggle.click()
    await expect(inbox.details).toContainText(widget.customer.email)
    await expect(inbox.details).toContainText(widget.customer.name)
  })
})
