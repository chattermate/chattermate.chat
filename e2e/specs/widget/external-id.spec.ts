import { test, expect, createWidgetApp, issueConversationToken, unique, AI_REPLY } from '@e2e'

// A site whose users may have no email names them by its own ID for them.
const MADE_UP_EMAIL = 'noemail.com'

test.describe('a signed-in user without an email', () => {
  test.use({ agentSettings: { transferToHuman: true, requireTokenAuth: true } })

  test('keeps their conversation on another device, and the team finds them by their ID @widget @inbox @leads', async ({ agent, widget, makeVisitor, llm, adminApi, inbox, peoplePage }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))
    const { apiKey } = await createWidgetApp(adminApi, unique('acme-site'))
    const externalId = unique('emp')
    const signIn = () => issueConversationToken(adminApi, apiKey, widget.widgetId, { externalId })

    await widget.embed({ token: await signIn() })
    await widget.open()
    await widget.send('Started on my laptop')
    await expect(widget.lastAgentMessage()).toHaveText('Happy to help!', AI_REPLY)

    const phone = await makeVisitor(widget.customer)
    await phone.embed({ token: await signIn() })
    await phone.open()
    await expect(phone.customerMessages).toHaveText(['Started on my laptop'])

    await inbox.goto()
    await inbox.openConversationWith(`Customer ${externalId}`)
    await inbox.openDetails()
    await expect(inbox.customerFact('Customer ID')).toHaveText(externalId)
    await expect(inbox.details).not.toContainText(MADE_UP_EMAIL)
    // Naming them answers with their record: still no made-up email
    await inbox.renameCustomer('Mei Chen')
    await expect(inbox.details).toContainText('Mei Chen')
    await expect(inbox.details).not.toContainText(MADE_UP_EMAIL)

    await peoplePage.goto()
    await peoplePage.showSignedIn()
    await peoplePage.search(externalId)
    await expect(peoplePage.person(externalId)).toContainText('Mei Chen')
    await expect(peoplePage.person(externalId)).not.toContainText(MADE_UP_EMAIL)
  })

  test('is asked for a name but not an email when handed to the team @widget @handover', async ({ agent, widget, llm, adminApi }) => {
    await llm.script(agent, (s) => s.otherwise().handOver('Connecting you with a teammate.'))
    const { apiKey } = await createWidgetApp(adminApi, unique('acme-site'))

    await widget.embed({ token: await issueConversationToken(adminApi, apiKey, widget.widgetId, { externalId: unique('emp') }) })
    await widget.open()
    await widget.send('I want to talk to a person')

    await expect(widget.contactForm.getByLabel('Name')).toBeVisible(AI_REPLY)
    await expect(widget.contactForm.getByLabel('Email')).toBeHidden()
  })

  test('never gets the chat of someone else whose email the site sent for both @widget @security', async ({ agent, widget, makeVisitor, llm, adminApi }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))
    const { apiKey } = await createWidgetApp(adminApi, unique('acme-site'))
    const email = `${unique('shared')}@example.com`

    await widget.embed({ token: await issueConversationToken(adminApi, apiKey, widget.widgetId, { externalId: unique('emp'), email }) })
    await widget.open()
    await widget.send('My private question')
    await expect(widget.lastAgentMessage()).toHaveText('Happy to help!', AI_REPLY)

    const colleague = await makeVisitor(widget.customer)
    await colleague.embed({ token: await issueConversationToken(adminApi, apiKey, widget.widgetId, { externalId: unique('emp'), email }) })
    await colleague.open()
    await colleague.send('Hello')
    await expect(colleague.lastAgentMessage()).toHaveText('Happy to help!', AI_REPLY)
    await expect(colleague.customerMessages).toHaveText(['Hello'])
  })
})
