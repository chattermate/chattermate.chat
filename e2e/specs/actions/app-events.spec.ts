import { test, expect, createJourney, AI_REPLY } from '@e2e'

const FORM_ERRORS = { step: 3, can_continue: false, errors: [{ field: 'postcode', message: 'Please enter a valid postcode' }] }
// Long enough (about five seconds of typing out) to still be on screen when the visitor answers
const POSTCODE_REPLY = [
  "That postcode doesn't look right. UK postcodes have an outward part and an inward part, like SW1A 1AA,",
  'and the one you entered is missing the second half. Could you check it against a recent letter or bill',
  'and type it again? If you have just moved, the postcode on your tenancy agreement or council tax bill works too.',
  'Once it is in, I will check your address again and we can carry on to the next step of signing up together.',
].join(' ')

test.describe('App events that ask the agent to reply', () => {
  test('the site reports an event with data, and the agent answers it in its own words @actions', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s
      .when(/form_checked/).reply('Nearly there: your postcode needs fixing.')
      .otherwise().reply('Happy to help!'))

    await widget.embed()
    await widget.open()
    await widget.siteReports('form_checked', { reply: true, data: FORM_ERRORS })

    await expect(widget.lastAgentMessage()).toHaveText('Nearly there: your postcode needs fixing.', AI_REPLY)
    // Nobody wrote anything: the reply is the agent's, not an answer to the visitor.
    await expect(widget.customerMessages).toHaveCount(0)
    // The event and its data reached the model fenced as data.
    const sent = (await llm.requests(agent)).at(-1)!
    expect(sent.lastUser).toContain('UNTRUSTED APP EVENT')
    expect(sent.lastUser).toContain('Please enter a valid postcode')
  })

  test('events sent together get one reply, and the journey still moves on them @actions @journeys', async ({ agent, widget, llm, adminApi }) => {
    await createJourney(adminApi, agent.id, {
      key: 'sign_up', name: 'Sign up', autoOpen: true,
      steps: [
        { id: 'details', title: 'Fill in your details', message: 'Fill in the form and I will check it for you.', done_when: [{ kind: 'event', value: 'form_saved' }] },
        { id: 'terms', title: 'Accept the terms', message: 'Last thing: accept the terms.', done_when: [{ kind: 'event', value: 'terms_accepted' }] },
      ],
    })
    await llm.script(agent, (s) => s.otherwise().reply('Saved. Only the terms are left.'))

    await widget.embed()
    await expect(widget.journeyProgress).toContainText('Fill in your details')
    await widget.siteReports(['form_checked', 'form_saved'], { reply: true, data: { step: 1 } })

    await expect(widget.journeyProgress).toContainText('Accept the terms')
    // The agent's reply first; the next step's message, which waits for a reply under way, after it.
    await expect(widget.agentMessages).toContainText(['Saved. Only the terms are left.', 'Last thing: accept the terms.'], AI_REPLY)
    const requests = await llm.requests(agent)
    expect(requests).toHaveLength(1)
    expect(requests[0].lastUser).toContain('form_checked')
    expect(requests[0].lastUser).toContain('form_saved')
  })

  test('an event without reply only moves the journey and never calls the model @actions', async ({ agent, widget, llm, adminApi }) => {
    await createJourney(adminApi, agent.id, {
      key: 'billing', name: 'Billing', autoOpen: true,
      steps: [
        { id: 'open', title: 'Open billing', message: 'Start by opening billing.', done_when: [{ kind: 'event', value: 'billing_opened' }] },
        { id: 'pay', title: 'Add a card', message: 'Now add a card.', done_when: [{ kind: 'event', value: 'card_added' }] },
      ],
    })
    await widget.embed()
    await expect(widget.journeyProgress).toContainText('Open billing')
    await widget.siteReports('billing_opened', { data: { ignored: true } })

    await expect(widget.journeyProgress).toContainText('Add a card')
    await expect(widget.agentMessages.last()).toHaveText('Now add a card.')
    expect(await llm.requests(agent)).toHaveLength(0)
  })

  test('a visitor who taps send while the event reply is still typing out gets their message sent and answered @actions', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s
      .when(/W7 1DL/).reply('Thanks, W7 1DL works.')
      .when(/form_checked/).reply(POSTCODE_REPLY)
      .otherwise().reply('Happy to help!'))

    // Real visitors see replies type out; the suite turns that off. The launcher
    // floats then, so the chat opens from the keyboard.
    await widget.allowMotion()
    await widget.embed()
    await widget.openWithKeyboard()
    await widget.siteReports('form_checked', { reply: true, data: FORM_ERRORS })

    // The reply has started and is still typing out: the button stops it
    await expect(widget.agentMessages.filter({ hasText: "That postcode doesn't look right." })).toHaveCount(1, AI_REPLY)
    await expect(widget.composerButton).toHaveAccessibleName('Stop')
    // With something typed, the same tap sends it (#557)
    await widget.tapSend('sorry, postcode is W7 1DL')

    await expect(widget.lastAgentMessage()).toHaveText('Thanks, W7 1DL works.', AI_REPLY)
    await expect(widget.messageInput).toHaveValue('')
  })
})
