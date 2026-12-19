import { test, expect, declareAction, env, setAllowedDomains, sql, uuid, AI_REPLY } from '@e2e'

// The customer site's app code registers open_page, send_invoice, set_currency,
// slow_open and fail_task; each test declares the ones it uses on its own agent.
const siteHost = new URL(env.customerSiteUrl).host
// One action for every country: the page sends its own links with setContext.
const COUNTRY_TERMS = 'I have read and accept the [terms of service]({{ctx.terms_url}}) & [privacy policy]({{ctx.privacy_url}}).'

test.describe('In-app actions', () => {
  test.beforeEach(async ({ adminApi, widget }) => {
    // Actions only run on a site the widget is limited to.
    await setAllowedDomains(adminApi, widget.widgetId, [siteHost])
  })

  test('the agent runs an action in the site, then answers from its result @actions @smoke', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'open_page')
    await llm.script(agent, (s) => s
      .when(/billing/i).callTool('open_page', { path: '/billing' }).thenReply('I opened your billing page.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Take me to billing')

    await expect(widget.appStatus).toHaveText('Opened /billing')
    await expect(widget.lastAgentMessage()).toHaveText('I opened your billing page.', AI_REPLY)
    const requests = await llm.requests(agent)
    // The result reached the model fenced as data, and the visitor's words came with it.
    const resumed = requests.at(-1)!
    expect(resumed.toolResults.join('\n')).toContain('UNTRUSTED APP ACTION RESULT')
    expect(resumed.toolResults.join('\n')).toContain('"path": "/billing"')
    expect(resumed.lastUser).toBe('Take me to billing')
  })

  test('an always-ask action shows what the site will do, waits for the visitor, and a no stops it @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Okay, I did not send it.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada')

    // The site says which invoice goes where, in its own words.
    const card = widget.actionConfirm('Send an invoice')
    await expect(card).toContainText('INV-7')
    await expect(card).toContainText('ada@example.com')
    await widget.declineAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Okay, I did not send it.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('0')
    expect((await llm.requests(agent)).at(-1)!.toolResults.join('\n')).toContain('The user declined this action')
  })

  test('an approved action runs once @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada')
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.appStatus).toHaveText('Sent invoice to ada@example.com')
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('an always-ask action shows its own text with links, and approving still runs it once @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice', {
      confirm_text: 'I have read and accept the [terms of service](https://example.com/terms) & [privacy policy](https://example.com/privacy).',
    })
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada')

    const card = widget.actionConfirm('Send an invoice')
    await expect(card).toContainText('I have read and accept the terms of service & privacy policy.')
    for (const [name, href] of [['terms of service', 'https://example.com/terms'], ['privacy policy', 'https://example.com/privacy']]) {
      const link = widget.actionConfirmLink('Send an invoice', name)
      await expect(link).toHaveAttribute('href', href)
      // A new tab, never the chat frame.
      await expect(link).toHaveAttribute('target', '_blank')
      await expect(link).toHaveAttribute('rel', /noopener/)
    }
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('confirm text takes its links from the page context, and a missing one shows its words only @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice', { confirm_text: COUNTRY_TERMS })
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))

    // This page sends its country's terms, and no privacy link.
    await widget.embed({ withActions: true, context: { terms_url: 'https://example.com/ie/terms' } })
    await widget.open()
    await widget.send('Send the invoice to Ada')

    const card = widget.actionConfirm('Send an invoice')
    await expect(card).toContainText('I have read and accept the terms of service & privacy policy.')
    await expect(card).not.toContainText('{{')
    await expect(widget.actionConfirmLink('Send an invoice', 'terms of service')).toHaveAttribute('href', 'https://example.com/ie/terms')
    await expect(widget.actionConfirmLink('Send an invoice', 'privacy policy')).toHaveCount(0)
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('a confirm card shown again after a reload keeps the page context links @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice', { confirm_text: COUNTRY_TERMS })
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTool('send_invoice', { to: 'ada@example.com' }).thenReply('Sent.')
      .otherwise().reply('Happy to help!'))
    const context = { terms_url: 'https://example.com/uk/terms', privacy_url: 'https://example.com/uk/privacy' }

    await widget.embed({ withActions: true, context })
    await widget.open()
    await widget.send('Send the invoice to Ada')
    await expect(widget.actionConfirmLink('Send an invoice', 'privacy policy')).toHaveAttribute('href', context.privacy_url)

    // The call is sent again on connect, before the page has sent its context.
    await widget.page.reload()
    await widget.open()
    await expect(widget.actionConfirmLink('Send an invoice', 'terms of service')).toHaveAttribute('href', context.terms_url)
    await expect(widget.actionConfirmLink('Send an invoice', 'privacy policy')).toHaveAttribute('href', context.privacy_url)
    await widget.approveAction('Send an invoice')

    await expect(widget.lastAgentMessage()).toHaveText('Sent.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('1')
  })

  test('an action that would overwrite shows what changes, and keeping it leaves it @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/currency/i).callTool('set_currency', { code: 'GBP' }).thenReply('Kept your currency.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Change my currency to pounds')

    const card = widget.actionConfirm('Set default currency')
    await expect(card).toContainText('USD')
    await expect(card).toContainText('GBP')
    await expect(card.getByRole('button', { name: 'Change to GBP' })).toBeVisible()
    await widget.declineAction('Set default currency', 'Keep USD')

    await expect(widget.actionReceipt('Kept USD')).toBeVisible()
    await expect(widget.lastAgentMessage()).toHaveText('Kept your currency.', AI_REPLY)
    await expect(widget.appCurrency).toHaveText('USD')
  })

  test('arguments that break the action\'s schema never reach the site @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'set_currency', { confirm: 'never' })
    await llm.script(agent, (s) => s
      .when(/currency/i).callTool('set_currency', { code: 42 }).thenReply('I could not change it.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Change my currency')

    await expect(widget.lastAgentMessage()).toHaveText('I could not change it.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('0')
    await expect(widget.appCurrency).toHaveText('USD')
    // The model is told what to fix, not that the site failed.
    expect((await llm.requests(agent)).at(-1)!.toolResults.join('\n')).toContain("don't match this action's schema")
  })

  test('two actions in a row each run, in order @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'open_page')
    await declareAction(adminApi, agent.id, 'set_currency', { confirm: 'never' })
    await llm.script(agent, (s) => s
      .when(/set up/i).callTools([
        { name: 'set_currency', arguments: { code: 'EUR' } },
        { name: 'open_page', arguments: { path: '/invoices/new' } },
      ]).thenReply('Done: euros, and your first invoice is open.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Set up my first invoice in euros')

    await expect(widget.lastAgentMessage()).toHaveText('Done: euros, and your first invoice is open.', AI_REPLY)
    await expect(widget.appCurrency).toHaveText('EUR')
    await expect(widget.appStatus).toHaveText('Opened /invoices/new')
    await expect(widget.appActionRuns).toHaveText('2')
  })

  test('an always-ask action then an asks-if-overwriting one: each gets its card, and both run @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTools([
        { name: 'send_invoice', arguments: { to: 'ada@example.com' } },
        { name: 'set_currency', arguments: { code: 'GBP' } },
      ]).thenReply('Invoice sent, and your currency is now GBP.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada and switch to pounds')
    await widget.approveAction('Send an invoice')
    await widget.approveAction('Set default currency')

    await expect(widget.lastAgentMessage()).toHaveText('Invoice sent, and your currency is now GBP.', AI_REPLY)
    await expect(widget.appCurrency).toHaveText('GBP')
    await expect(widget.appActionRuns).toHaveText('2')
  })

  test('two cards asked for in one answer each get their card, and both run @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callToolsAtOnce([
        { name: 'send_invoice', arguments: { to: 'ada@example.com' } },
        { name: 'set_currency', arguments: { code: 'GBP' } },
      ]).thenReply('Invoice sent, and your currency is now GBP.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada and switch to pounds')
    await widget.approveAction('Send an invoice')
    await widget.approveAction('Set default currency')

    await expect(widget.lastAgentMessage()).toHaveText('Invoice sent, and your currency is now GBP.', AI_REPLY)
    await expect(widget.appCurrency).toHaveText('GBP')
    await expect(widget.appActionRuns).toHaveText('2')
  })

  test('declining the first card still asks about the second, and the agent hears both @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTools([
        { name: 'send_invoice', arguments: { to: 'ada@example.com' } },
        { name: 'set_currency', arguments: { code: 'GBP' } },
      ]).thenReply('No invoice sent; your currency is now GBP.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada and switch to pounds')
    await widget.declineAction('Send an invoice')
    await widget.approveAction('Set default currency')

    await expect(widget.lastAgentMessage()).toHaveText('No invoice sent; your currency is now GBP.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('1')
    const told = (await llm.requests(agent)).at(-1)!.toolResults.join('\n')
    expect(told).toContain('The user declined this action')
    expect(told).toContain('"currency": "GBP"')
  })

  test('a second card nobody answers is not dropped: the visitor is told once they come back @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTools([
        { name: 'send_invoice', arguments: { to: 'ada@example.com' } },
        { name: 'set_currency', arguments: { code: 'GBP' } },
      ]).thenReply('Invoice sent. I did not change your currency, since I got no answer.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada and switch to pounds')
    await widget.approveAction('Send an invoice')
    await expect(widget.actionConfirm('Set default currency')).toBeVisible()
    await expect(widget.appActionRuns).toHaveText('1')

    // The visitor leaves the card; by the time they come back its time is up.
    sql(`UPDATE agent_action_calls SET created_at = now() - interval '1 hour'
         WHERE agent_id = '${uuid(agent.id)}' AND status = 'pending'`)
    await widget.page.reload()
    await widget.open()

    await expect(widget.lastAgentMessage()).toHaveText('Invoice sent. I did not change your currency, since I got no answer.', AI_REPLY)
    // Not asked again, and nothing ran on the page after the reload
    await expect(widget.actionConfirm('Set default currency')).toHaveCount(0)
    await expect(widget.appActionRuns).toHaveText('0')
    // A card nobody answered is not an app failure: the agent must not report a timeout.
    const told = (await llm.requests(agent)).at(-1)!.toolResults.join('\n')
    expect(told).toContain('did not answer the confirm card in time')
    expect(told).not.toContain('No answer came back from the app')
  })

  test('a message written instead of answering the second card is answered, the card goes, and asking again runs it @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'send_invoice')
    await declareAction(adminApi, agent.id, 'set_currency')
    await llm.script(agent, (s) => s
      .when(/invoice/i).callTools([
        { name: 'send_invoice', arguments: { to: 'ada@example.com' } },
        { name: 'set_currency', arguments: { code: 'GBP' } },
      ]).thenReply('Invoice sent. I left your currency as it was.')
      .when(/what would/i).reply('It would show prices in pounds.')
      .when(/switch to pounds now/i).callTool('set_currency', { code: 'GBP' }).thenReply('Your currency is now GBP.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Send the invoice to Ada and switch to pounds')
    await widget.approveAction('Send an invoice')
    await expect(widget.actionConfirm('Set default currency')).toBeVisible()

    // The visitor writes back instead of answering the card: it is not held or refused.
    await widget.send('What would that change?')
    await expect(widget.actionConfirm('Set default currency')).toHaveCount(0)
    await expect(widget.lastAgentMessage()).toHaveText('It would show prices in pounds.', AI_REPLY)
    await expect(widget.appCurrency).not.toHaveText('GBP')
    await expect(widget.appActionRuns).toHaveText('1')
    const passed = (await llm.requests(agent)).find((r) => r.toolResults.join('\n').includes('instead of answering the confirm card'))
    expect(passed, 'the agent heard the card was passed over').toBeTruthy()

    await widget.send('OK, switch to pounds now')
    await widget.approveAction('Set default currency')
    await expect(widget.lastAgentMessage()).toHaveText('Your currency is now GBP.', AI_REPLY)
    await expect(widget.appCurrency).toHaveText('GBP')
  })

  test('a failing action is reported to the agent @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'fail_task')
    await llm.script(agent, (s) => s
      .when(/task/i).callTool('fail_task', {}).thenReply('That did not work, sorry.')
      .otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Do the task')

    await expect(widget.lastAgentMessage()).toHaveText('That did not work, sorry.', AI_REPLY)
    expect((await llm.requests(agent)).at(-1)!.toolResults.join('\n')).toContain('No permission for that')
  })

  test('a dropped connection mid-action still runs it exactly once @actions', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'slow_open')
    await llm.script(agent, (s) => s
      .when(/billing/i).callTool('slow_open', { path: '/billing' }).thenReply('Billing is open.')
      .otherwise().reply('Happy to help!'))
    const connection = await widget.watchConnection()

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Open billing')
    await expect(widget.appStatus).toHaveText('Working')
    await connection.drop()

    await expect(widget.lastAgentMessage()).toHaveText('Billing is open.', AI_REPLY)
    await expect(widget.appActionRuns).toHaveText('1')
  })
})

test.describe('In-app actions are withheld', () => {
  test('on a widget not limited to the site, the agent is offered no actions @actions @security', async ({ agent, widget, llm, adminApi }) => {
    await declareAction(adminApi, agent.id, 'open_page')
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Take me to billing')

    await expect(widget.lastAgentMessage()).toHaveText('Happy to help!', AI_REPLY)
    expect((await llm.requests(agent)).at(-1)!.tools).not.toContain('open_page')
  })

  test('an action the agent has turned off is not offered @actions', async ({ agent, widget, llm, adminApi }) => {
    await setAllowedDomains(adminApi, widget.widgetId, [siteHost])
    await declareAction(adminApi, agent.id, 'open_page', { enabled: false })
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))

    await widget.embed({ withActions: true })
    await widget.open()
    await widget.send('Take me to billing')

    await expect(widget.lastAgentMessage()).toHaveText('Happy to help!', AI_REPLY)
    expect((await llm.requests(agent)).at(-1)!.tools).not.toContain('open_page')
  })
})
