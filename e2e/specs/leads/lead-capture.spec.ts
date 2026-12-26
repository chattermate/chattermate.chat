import { test, expect, AI_REPLY, bookDemoWithTime, capturedDetail, DEMO_TIME, TEAM_SIZE } from '@e2e'

/** Opens the reminder an agent gets once the visitor has typed a number (backend lead_given.py). */
const GIVEN_NUMBER_NOTE = 'THE VISITOR HAS TYPED A LONG NUMBER'

interface People { items: Array<{ id: string; email: string | null }> }
interface Person { name: string | null; email: string | null; lead_stage: string; captured_attributes: Record<string, unknown> }

test.describe('lead capture', () => {
  test.use({ agentSettings: { leadCapture: true } })

  test('a visitor who shares their details shows up as a lead, with what they told us @leads', async ({ agent, widget, llm, peoplePage, adminApi }) => {
    const { email, name } = widget.customer
    await llm.script(agent, (s) => s
      .when(/@/).captureLead('Thanks! Someone from sales will reach out.', { email, name, company: 'Acme Corp' })
      .otherwise().reply('Happy to set that up — what is your email?'))

    await widget.embed()
    await widget.open()
    await widget.send('I would like a demo')
    // A visitor answers the question once it is asked; replies to back-to-back
    // messages are produced concurrently and may arrive in either order.
    await expect(widget.lastAgentMessage()).toHaveText('Happy to set that up — what is your email?', AI_REPLY)
    await widget.send(`Sure, I am ${name}, ${email}`)
    await expect(widget.lastAgentMessage()).toHaveText('Thanks! Someone from sales will reach out.', AI_REPLY)

    await peoplePage.goto()
    await peoplePage.findLead(email)
    await expect(peoplePage.person(email)).toContainText('Lead')

    const [found] = (await adminApi.get<People>('/people', { params: { search: email } })).items
    const person = await adminApi.get<Person>(`/people/${found.id}`)
    expect(person).toMatchObject({ name, email })
    expect(JSON.stringify(person.captured_attributes)).toContain('Acme Corp')
  })

  test('a detail the business added to the lead form is saved on the lead @leads', async ({ agent, widget, llm, adminApi }) => {
    const prompt = await bookDemoWithTime(agent, widget, llm, adminApi, 'Tuesday 3pm', { [TEAM_SIZE.key]: '11-50' })

    // The agent is told where the detail goes, so it doesn't invent a field for it
    expect(prompt).toContain(`[key: ${DEMO_TIME.key}]`)
    expect(prompt).toContain('lead_extra')
    await expect.poll(() => capturedDetail(adminApi, widget.customer.email, DEMO_TIME.key)).toBe('Tuesday 3pm')
    expect(await capturedDetail(adminApi, widget.customer.email, TEAM_SIZE.key)).toBe('11-50')
  })

  test('a detail with fixed answers keeps only one of them @leads', async ({ agent, widget, llm, adminApi }) => {
    const prompt = await bookDemoWithTime(agent, widget, llm, adminApi, 'Monday 11am', { [TEAM_SIZE.key]: 'about 30 people' })

    expect(prompt).toContain('Team size (exactly one of: 1-10 | 11-50 | 51+)')
    // The visitor's own words aren't an option, so the picklist stays clean; the rest is saved
    await expect.poll(() => capturedDetail(adminApi, widget.customer.email, DEMO_TIME.key)).toBe('Monday 11am')
    expect(await capturedDetail(adminApi, widget.customer.email, TEAM_SIZE.key)).toBeUndefined()
  })

  test('the visitor is asked for their details only after a reply that helped @leads', async ({ agent, widget, llm }) => {
    const miss = "I couldn't find the price for fries with ranch dust in our menu."
    const answer = 'Classic fries are 4.50 €.'
    await llm.script(agent, (s) => s
      .when(/ranch dust/i).replyAndAskForDetails(miss, "What's your name?", { couldNotAnswer: true })
      .otherwise().replyAndAskForDetails(answer, "What's the best email to reach you?"))

    await widget.embed()
    await widget.open()
    await widget.send('How much is french fries with ranch dust?')
    await expect(widget.lastAgentMessage()).toHaveText(miss, AI_REPLY)

    await widget.send('How much are classic fries?')
    await expect(widget.lastAgentMessage()).toContainText(answer, AI_REPLY)
    await expect(widget.lastAgentMessage()).toContainText("What's the best email to reach you?")
  })

  test('a visitor is not asked twice in one reply, nor for a number they already typed @leads', async ({ agent, widget, llm }) => {
    const answer = 'Facials are 45 €.'
    const ask = 'Would you like to share your number so our team can book it for you?'
    const booked = 'Noted, Friday at 3 pm. The team will confirm.'
    await llm.script(agent, (s) => s
      .when(/friday/i).reply(booked)
      .otherwise().replyAndAskForDetails(`${answer} ${ask}`, 'Would you like to share your number so our team can book a time?'))

    await widget.embed()
    await widget.open()
    await widget.send('How much is a facial?')
    await expect(widget.lastAgentMessage()).toHaveText(`${answer} ${ask}`, AI_REPLY)
    expect(JSON.stringify(await llm.requests(agent))).not.toContain(GIVEN_NUMBER_NOTE)

    await widget.send('friday 3 pm sam 99990123')
    await expect(widget.lastAgentMessage()).toHaveText(booked, AI_REPLY)
    expect(JSON.stringify(await llm.requests(agent))).toContain(GIVEN_NUMBER_NOTE)
  })
})
