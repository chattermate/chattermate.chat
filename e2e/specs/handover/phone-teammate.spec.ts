import { test, expect, channels, env, isAvailable, registerPushDevice, unique, AI_REPLY } from '@e2e'

// A phone locks and its dashboard stops sending heartbeats, yet push still
// reaches it. A teammate signed in on their phone keeps getting handovers;
// one reachable only by push to a laptop browser does not.

const QUIET = { timeout: env.presenceTimeoutMs * 3 }

test.describe('a teammate on their phone', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('keeps getting handovers after the phone locks @handover', async ({ agent, handoverTeam, makeMember, llm, adminApi, request }) => {
    const { groupId } = await handoverTeam()
    const onPhone = await makeMember({ groupIds: [groupId] })
    const onLaptop = await makeMember({ groupIds: [groupId] })
    await registerPushDevice(onPhone.api, unique('phone-token'), { phone: true })
    await registerPushDevice(onLaptop.api, unique('laptop-token'), { phone: false })
    await llm.script(agent, (s) => s.otherwise().handOver('Let me connect you with the team.'))
    const whatsapp = await channels.WhatsApp({ api: adminApi, request, agentId: agent.id })

    // Neither dashboard is open: the laptop drops out, the phone does not
    await expect.poll(() => isAvailable(adminApi, onLaptop.id), QUIET).toBe(false)
    expect(await isAvailable(adminApi, onPhone.id)).toBe(true)

    const chat = whatsapp.chatWith(unique('Priya'))
    await chat.send('I need to talk to someone')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Let me connect you with the team.'])
    const prompts = (await llm.requests(agent)).map((r) => r.lastUser).join('\n')
    expect(prompts).toContain('(1 online)')
  })
})
