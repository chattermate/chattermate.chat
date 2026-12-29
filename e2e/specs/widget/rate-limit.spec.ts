import { test, expect, limitMessages, AI_REPLY } from '@e2e'

// An address reserved for documentation, so it is nobody's
const VISITOR_IP = '203.0.113.24'
const MESSAGES_PER_DAY = 3

// The counters live in Redis, so @redis (nightly).
test('browsing never uses up a visitor\'s messages, which are still limited @widget @redis', async ({ agent, widget, llm, adminApi }) => {
  await limitMessages(adminApi, agent.id, { perDay: MESSAGES_PER_DAY, perSecond: 10 })
  await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))
  await widget.visitFrom(VISITOR_IP)

  await widget.embed()
  await widget.open()
  // More pages than the visitor may send messages
  for (let page = 0; page < MESSAGES_PER_DAY; page++) {
    await widget.page.reload()
    await widget.open()
  }
  await expect(widget.errorBanner).toBeHidden()

  for (let sent = 1; sent <= MESSAGES_PER_DAY; sent++) {
    await widget.send(`Question ${sent}`)
    await expect(widget.agentMessages).toHaveText(Array<string>(sent).fill('Happy to help!'), AI_REPLY)
  }

  await widget.send('One too many')
  await expect(widget.errorBanner).toContainText('Daily request limit reached')
  await expect(widget.agentMessages).toHaveCount(MESSAGES_PER_DAY)
})
