import { test, expect, createJourney, customizeAgent, declareAction, env, setAllowedDomains, AI_REPLY } from '@e2e'

// The Ask anything panel draws what the page adds (a confirm card, a reply chip,
// a guide and its receipts) itself: the visitor never leaves it (#535).
const siteHost = new URL(env.customerSiteUrl).host

test.describe('Ask anything agents', () => {
  test.beforeEach(async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, { chat_style: 'ASK_ANYTHING' })
    await setAllowedDomains(adminApi, widget.widgetId, [siteHost])
  })

  test.afterEach(async ({ widget }) => {
    // Still the palette: nothing handed the visitor over to the chat panel.
    await expect(widget.askBox).toBeVisible()
    await expect(widget.messageInput).toBeHidden()
  })

  test('an always-ask action shows its card in the panel, and a yes runs it once @actions @widget', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.openAskAnything()
    await widget.ask('Send the invoice to Ada')

    await expect(widget.actionConfirm('Send an invoice')).toContainText('ada@example.com')
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAnswer()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.actionReceipt('Send an invoice: done')).toBeVisible()
    await expect(widget.appStatus).toHaveText('Sent invoice to ada@example.com')
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('a message the site shows keeps its chip, and tapping it gets the answer @actions @widget', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Great, let us start with billing.'))

    await widget.embed({ prompt: { message: 'Want help setting up billing?', suggestions: ['Yes please'], open: true } })
    await expect(widget.lastAnswer()).toHaveText('Want help setting up billing?')
    await widget.replyChip('Yes please').click()

    await expect(widget.lastQuestion()).toHaveText('Yes please')
    await expect(widget.lastAnswer()).toHaveText('Great, let us start with billing.', AI_REPLY)
  })

  test('a guide walks the visitor through in the panel: its card, step messages, a reply that runs an action, and its button @journeys @widget', async ({ agent, widget, adminApi, llm }) => {
    await declareAction(adminApi, agent.id, 'open_page')
    await createJourney(adminApi, agent.id, {
      key: 'ask_guide', name: 'First invoice', autoOpen: true, finish: "You're all set!",
      steps: [
        { id: 'billing', title: 'Open billing', message: 'Start by opening your billing settings.', done_when: [{ kind: 'event', value: 'billing_opened' }] },
        {
          id: 'page', title: 'Open the invoices page', message: 'Now let me open your invoices for you.',
          chips: [{ label: 'Open it for me', kind: 'action', value: 'open_page' }],
          allowed_actions: ['open_page'], done_when: [{ kind: 'action', value: 'open_page' }],
        },
      ],
    })

    await widget.embed({ withActions: true })
    await expect(widget.journeyProgress).toContainText('0 of 2')
    await expect(widget.lastAnswer()).toHaveText('Start by opening your billing settings.')

    await widget.siteReports('billing_opened')
    await expect(widget.journeyProgress).toContainText('1 of 2')
    await expect(widget.lastAnswer()).toHaveText('Now let me open your invoices for you.')

    await widget.replyChip('Open it for me').click()
    await expect(widget.appActionRuns).toHaveText('1')
    await expect(widget.lastQuestion()).toHaveText('Open it for me')
    await expect(widget.actionReceipt('Go to a page: done')).toBeVisible()
    await expect(widget.journeyProgress).toContainText('Done')
    await expect(widget.lastAnswer()).toHaveText("You're all set!")
    expect(await llm.requests(agent)).toHaveLength(0)

    // Its button works from the panel too.
    await widget.hideJourney()
    await expect(widget.journeyProgress).toBeHidden()
  })
})
