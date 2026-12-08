import { test, expect, channels, chatsWithAgent, env, isAvailable, InboxPage, unique, AI_REPLY } from '@e2e'

// A teammate who closes the dashboard (or whose laptop sleeps) without signing
// out stays switched Online. Handovers must stop routing to them once their
// dashboard goes quiet, and reach them again when they come back.

const QUIET = { timeout: env.presenceTimeoutMs * 3 }

test.describe('a teammate who left without signing out', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('gets no handovers once their dashboard goes quiet, and gets them again on coming back @handover', async ({ agent, inbox, handoverTeam, llm, adminApi, request }) => {
    const { member } = await handoverTeam()
    await llm.script(agent, (s) => s.otherwise().handOver('Let me connect you with the team.'))
    const whatsapp = await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })
    const handoverPrompts = async () => (await llm.requests(agent)).map((r) => r.lastUser).join('\n')

    // The open dashboard keeps them available well past the timeout of their sign-in
    const signedInAt = Date.now()
    await expect.poll(
      async () => Date.now() - signedInAt > env.presenceTimeoutMs && (await isAvailable(adminApi, member.id)),
      QUIET,
    ).toBe(true)

    // Tab closed, no sign-out: they drop out once the dashboard goes quiet
    const context = inbox.page.context()
    await inbox.page.close()
    await expect.poll(() => isAvailable(adminApi, member.id), QUIET).toBe(false)

    const first = whatsapp.chatWith(unique('Nora'))
    await first.send('I need to talk to someone')
    await expect.poll(() => first.replies(), AI_REPLY).toEqual(['Let me connect you with the team.'])
    expect(await handoverPrompts()).toContain('(0 online)')
    const [waiting] = await chatsWithAgent(adminApi, agent.id)
    expect(waiting).toMatchObject({ status: 'transferred', user_id: null })

    // Back at the dashboard, still signed in: handovers reach them again
    await new InboxPage(await context.newPage()).goto()
    await expect.poll(() => isAvailable(adminApi, member.id), QUIET).toBe(true)

    const second = whatsapp.chatWith(unique('Omar'))
    await second.send('Can a person help me?')
    await expect.poll(() => second.replies(), AI_REPLY).toEqual(['Let me connect you with the team.'])
    expect(await handoverPrompts()).toContain('(1 online)')
  })
})
