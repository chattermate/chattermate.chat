import { test, expect, env, askForAPerson, chatsWithAgent, NO_COOKIES, sendOnAgentSocket, signInCookies } from '@e2e'

// When a person takes a chat over, the visitor's widget says who joined. Only
// the person the chat is assigned to may say so, and the name is theirs: any
// teammate's dashboard socket could otherwise make one up.

const DASHBOARD = env.frontendUrl
const MADE_UP = 'Bank Security Team'

test.describe('the takeover note in the widget', () => {
  test.use({ agentSettings: { transferToHuman: true } })

  test('names the teammate from their own account; a made-up name, or a teammate the chat isn\'t assigned to, is ignored @security @handover', async ({ agent, widget, inbox, llm, handoverTeam, makeMember, adminApi, playwright }) => {
    await askForAPerson(agent, widget, llm)
    await inbox.goto()
    await inbox.openConversationWith(widget.customer.name)
    await inbox.takeOver()
    const { member } = await handoverTeam()
    await expect(widget.joinedNote(member.name)).toHaveCount(1)
    const [{ session_id: sessionId }] = await chatsWithAgent(adminApi, agent.id)

    const cookieOf = async (person: { email: string; password: string }) => {
      const context = await playwright.request.newContext(NO_COOKIES)
      try { return await signInCookies(context, person.email, person.password) } finally { await context.dispose() }
    }
    const teammate = await makeMember()
    const teammateCookie = await cookieOf(teammate)
    const ownerCookie = await cookieOf(member)

    // A teammate who doesn't hold the chat, under any name
    await sendOnAgentSocket(DASHBOARD, teammateCookie, 'taken_over', { session_id: sessionId, user_name: MADE_UP })
    await sendOnAgentSocket(DASHBOARD, teammateCookie, 'taken_over', { session_id: sessionId, user_name: teammate.name })
    // The one who holds it, sending a made-up name and picture
    await sendOnAgentSocket(DASHBOARD, ownerCookie, 'taken_over', {
      session_id: sessionId, user_name: MADE_UP, profile_picture: 'https://attacker.example/x.png',
    })

    // Only the holder's own name, twice now; never the made-up one or the teammate's
    await expect(widget.joinedNote(member.name)).toHaveCount(2)
    await expect(widget.joinedNote(MADE_UP)).toHaveCount(0)
    await expect(widget.joinedNote(teammate.name)).toHaveCount(0)
  })
})
