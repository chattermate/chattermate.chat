import { test, expect, channels, unique, AI_REPLY, type FakeLlm, type ScriptedAgent } from '@e2e'

// A business corrects its AI where it sees the wrong answer, and the AI uses the
// right one from the next message on. The fake model can't show it obeys, so
// these check what the backend tells it.

const QUESTION = 'How much is the Pro plan?'
const WRONG = 'I am not sure about prices.'
const RIGHT = 'Pro is $49 a month, billed yearly.'

/** What the agent was told before its latest reply. */
async function latestPrompt(llm: FakeLlm, agent: ScriptedAgent): Promise<string> {
  return (await llm.requests(agent)).at(-1)?.system ?? ''
}

test.describe('Train your AI', () => {
  test('an answer improved in the inbox is what the AI knows in the next message @agents', async ({ agent, llm, adminApi, request, adminInbox, trainPage }) => {
    const customer = unique('Tess')
    await llm.script(agent, (s) => s.when(/pro plan/i).reply(WRONG).otherwise().reply('Happy to help!'))
    const chat = (await channels.Telegram({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    await chat.send(QUESTION)
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual([WRONG])
    expect(await latestPrompt(llm, agent)).not.toContain(RIGHT)

    await adminInbox.goto()
    await adminInbox.openConversationWith(customer)
    await trainPage.improve(WRONG)
    await expect(trainPage.question).toHaveValue(QUESTION)
    await trainPage.write({ answer: RIGHT })
    await trainPage.expectSaved()

    // The customer was sent nothing, and the next reply is written knowing the answer
    await chat.send('And do you have a trial?')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual([WRONG, 'Happy to help!'])
    const prompt = await latestPrompt(llm, agent)
    expect(prompt).toContain(QUESTION)
    expect(prompt).toContain(RIGHT)

    await trainPage.open(agent.id)
    await expect(trainPage.row(QUESTION)).toContainText(RIGHT)
  })

  test('a wrong answer found while testing is put right there, and visitors never see the button @agents', async ({ agent, widget, llm, trainPage }) => {
    await llm.script(agent, (s) => s.when(/pro plan/i).reply(WRONG).otherwise().reply('Noted.'))
    await trainPage.openPreview(agent.id)
    await trainPage.askInPreview(QUESTION)
    await expect(trainPage.preview.getByText(WRONG)).toBeVisible(AI_REPLY)
    await trainPage.improveInPreview()
    await expect(trainPage.question).toHaveValue(QUESTION)
    await trainPage.write({ answer: RIGHT })
    await trainPage.expectSavedFromPreview()

    await trainPage.askInPreview('Anything else?')
    await expect(trainPage.preview.getByText('Noted.')).toBeVisible(AI_REPLY)
    expect(await latestPrompt(llm, agent)).toContain(RIGHT)

    await widget.embed()
    await widget.open()
    await widget.send(QUESTION)
    await expect(widget.lastAgentMessage()).toContainText(WRONG, AI_REPLY)
    await expect(widget.answerButtons('Copy answer')).toBeVisible()
    await expect(widget.answerButtons('Improve this answer')).toHaveCount(0)
  })

  test('an answer switched off or deleted is not used any more @agents', async ({ agent, widget, llm, trainPage }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Noted.'))
    await trainPage.open(agent.id)
    await trainPage.add(QUESTION, RIGHT)
    await trainPage.expectSaved()
    await trainPage.add('Do you ship to Norway?', 'Yes, in 3 days.')
    await expect(trainPage.row('Do you ship to Norway?')).toBeVisible()

    await trainPage.switchOff(QUESTION)
    await widget.embed()
    await widget.open()
    await widget.send('Hello')
    await expect(widget.lastAgentMessage()).toHaveText('Noted.', AI_REPLY)
    const prompt = await latestPrompt(llm, agent)
    expect(prompt).not.toContain(RIGHT)
    expect(prompt).toContain('Yes, in 3 days.')

    await trainPage.remove('Do you ship to Norway?')
    await widget.send('Hello again')
    await expect(widget.agentMessages.filter({ hasText: 'Noted.' })).toHaveCount(2, AI_REPLY)
    expect(await latestPrompt(llm, agent)).not.toContain('Yes, in 3 days.')
  })

  test('teaching the same question again shows the answer there is, and replaces it on request @agents', async ({ agent, trainPage }) => {
    await trainPage.open(agent.id)
    await trainPage.add(QUESTION, RIGHT)
    await trainPage.expectSaved()

    await trainPage.add('how much is the PRO plan', 'Pro is $59 a month.')
    await expect(trainPage.refusal).toContainText(RIGHT)
    await trainPage.replaceWithMine()

    await expect(trainPage.dialog).toBeHidden()
    await expect(trainPage.row('how much is the PRO plan')).toContainText('$59')
    await expect(trainPage.row(RIGHT)).toHaveCount(0)
  })
})
