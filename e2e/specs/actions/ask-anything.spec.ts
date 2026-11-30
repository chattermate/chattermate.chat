import { test, expect, customizeAgent, declareAction, env, setAllowedDomains, AI_REPLY } from '@e2e'

// The Ask anything panel only draws plain answers. Anything the visitor has to
// tap (a confirm card, a reply chip) must still reach them there (#535).
const siteHost = new URL(env.customerSiteUrl).host

test.describe('Ask anything agents', () => {
  test.beforeEach(async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, { chat_style: 'ASK_ANYTHING' })
    await setAllowedDomains(adminApi, widget.widgetId, [siteHost])
  })

  test('an always-ask action shows its card, and a yes runs it once @actions @widget', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.openAskAnything()
    await widget.ask('Send the invoice to Ada')

    await expect(widget.actionConfirm('Send an invoice')).toContainText('ada@example.com')
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.appStatus).toHaveText('Sent invoice to ada@example.com')
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('a message the site shows keeps its chip, and tapping it gets the answer @actions @widget', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Great, let us start with billing.'))

    await widget.embed({ prompt: { message: 'Want help setting up billing?', suggestions: ['Yes please'], open: true } })
    await expect(widget.agentMessages.last()).toHaveText('Want help setting up billing?')
    await widget.replyChip('Yes please').click()

    await expect(widget.lastAgentMessage()).toHaveText('Great, let us start with billing.', AI_REPLY)
  })
})
