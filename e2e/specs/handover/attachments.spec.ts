import { test, expect, env, logoPng, unique, AI_REPLY, type ChatWidget, type FakeLlm, type InboxPage, type TestAgent } from '@e2e'

test.describe('attachments', () => {
  test.use({ agentSettings: { transferToHuman: true, allowAttachments: true } })

  /** A teammate has taken over the chat, and said nothing yet. */
  async function teammateJoins(agent: TestAgent, widget: ChatWidget, inbox: InboxPage, llm: FakeLlm): Promise<void> {
    await llm.script(agent, (s) => s.otherwise().handOver('Let me connect you with a teammate.'))
    await widget.embed()
    await widget.open()
    await widget.send('I need a person')
    await widget.shareContactDetails()
    await inbox.goto()
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
  }

  /** A teammate has taken over and replied. */
  async function withATeammate(agent: TestAgent, widget: ChatWidget, inbox: InboxPage, llm: FakeLlm): Promise<void> {
    await teammateJoins(agent, widget, inbox, llm)
    await inbox.reply('Please send me the receipt.')
    await expect(widget.lastAgentMessage()).toHaveText('Please send me the receipt.', AI_REPLY)
  }

  test('a customer sends a file to the teammate, who can open it — and only through a signed link @handover', async ({ agent, widget, inbox, llm, request }) => {
    await withATeammate(agent, widget, inbox, llm)

    const content = `Receipt ${unique('R')} — total 42.00`
    await widget.sendFile({ name: 'receipt.txt', mimeType: 'text/plain', content }, 'Here it is')

    const link = inbox.attachment('receipt.txt')
    await expect(link).toBeVisible(AI_REPLY)
    const href = await link.getAttribute('href')
    expect((await (await inbox.page.request.get(href!)).text())).toBe(content)

    // The stored file is not reachable without the signature.
    const unsigned = new URL(href!, 'http://x').pathname
    expect((await request.get(`${env.backendUrl}${unsigned}`)).status()).toBe(403)
  })

  test('a customer can send a file as soon as a teammate joins, before they reply @handover', async ({ agent, widget, inbox, llm }) => {
    await teammateJoins(agent, widget, inbox, llm)
    await widget.sendFile({ name: 'receipt.txt', mimeType: 'text/plain', content: 'Total 42.00' }, 'Here it is')
    await expect(inbox.attachment('receipt.txt')).toBeVisible(AI_REPLY)
  })

  test('a teammate sends a picture, which shows in the chat @handover', async ({ agent, widget, inbox, llm }) => {
    await withATeammate(agent, widget, inbox, llm)
    await inbox.replyWithFile({ name: 'valve.png', mimeType: 'image/png', content: logoPng() }, 'This is the valve')
    await expect(widget.attachment('valve.png')).toBeVisible(AI_REPLY)
    await expect(inbox.attachment('valve.png')).toBeVisible()
  })

  test('a page named as a picture is refused, and the message can still be sent @handover @security', async ({ agent, widget, inbox, llm }) => {
    await withATeammate(agent, widget, inbox, llm)

    await widget.chooseFile({ name: 'shot.png', mimeType: 'image/png', content: '<html><script>alert(1)</script></html>' })
    await expect(widget.errorBanner).toContainText('isn\'t supported')
    await widget.send('Sorry, wrong file')
    await expect(inbox.lastCustomerMessage()).toContainText('Sorry, wrong file')
    await expect(inbox.attachment('shot.png')).toHaveCount(0)
  })
})
