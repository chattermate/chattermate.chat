import { test, expect, channels, logoPng, unique, AI_REPLY } from '@e2e'

// A teammate's files leave through the same step on every channel (what each
// platform takes is unit tested), so one channel is enough here.
test.describe('files on a channel', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('a picture reaches a Telegram customer as a picture, and a file Telegram does not show as a link that opens @channels @handover', async ({ agent, llm, adminApi, request, inbox }) => {
    await llm.script(agent, (s) => s.otherwise().handOver('Let me connect you with a teammate.'))
    const customer = unique('Tess')
    const chat = (await channels.Telegram({ api: adminApi, request, agentId: agent.id })).chatWith(customer)
    await chat.send('I need a person')
    await inbox.goto()
    await inbox.openConversationWith(customer)
    await inbox.takeOver()

    await inbox.replyWithFile({ name: 'valve.png', mimeType: 'image/png', content: logoPng() }, 'This is the valve')
    await expect.poll(async () => (await chat.photos()).length, AI_REPLY).toBe(1)
    expect(await chat.replies()).toContain('This is the valve')

    await inbox.replyWithFile({ name: 'steps.txt', mimeType: 'text/plain', content: 'Turn it left.' }, 'And how to turn it')
    await expect.poll(async () => (await chat.replies()).at(-1), AI_REPLY).toMatch(/^And how to turn it\n\nsteps\.txt: http/)
    const link = (await chat.replies()).at(-1)!.split('steps.txt: ')[1]
    expect(await (await request.get(link)).text()).toBe('Turn it left.')
  })
})
