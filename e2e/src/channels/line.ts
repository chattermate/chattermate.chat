import { connectLine, routeToAgent } from '../api/channels'
import { FakeExternals, type RecordedCall } from '../fakes/externals'
import { unique } from '../support/ids'
import { step } from '../support/step'
import { Chat, digits, hmac, postWebhook, sentWith, type ChannelConnector } from './chat'

interface LineMessages { messages: Array<{ type: string; text?: string }> }
interface LinePush extends LineMessages { to: string }
interface LineReply extends LineMessages { replyToken: string }

/** How a message reached the customer: the free Reply API, or a push that counts toward the quota. */
export type LineDelivery = 'reply' | 'push'

interface LineSent { via: LineDelivery; text: string }

interface LineChatDriver {
  deliver: (text: string) => Promise<void>
  sent: () => Promise<LineSent[]>
  unnamedLabel: string
  answerProfile: (name?: string) => Promise<void>
  refuseNextReplyToken: () => Promise<void>
}

/** A LINE chat whose customer can start sharing their profile partway through. */
export class LineChat extends Chat {
  private readonly driver: LineChatDriver

  constructor(customerName: string, driver: LineChatDriver) {
    super('LINE', customerName, driver.deliver,
      async () => (await driver.sent()).map((m) => m.text), driver.unnamedLabel)
    this.driver = driver
  }

  /** The customer adds the account as a friend: LINE's profile lookup now gives this name. */
  sharesProfileAs(name: string): Promise<void> {
    return step(`${this.customerName} adds the LINE account as a friend (profile name "${name}")`,
      () => this.driver.answerProfile(name))
  }

  /** How each message the business sent reached the customer, oldest first. */
  async deliveries(): Promise<LineDelivery[]> {
    return (await this.driver.sent()).map((m) => m.via)
  }

  /** LINE refuses the reply token of the customer's next message (it expired, say). */
  refusesNextReplyToken(): Promise<void> {
    return step(`LINE refuses the reply token of ${this.customerName}'s next message`,
      () => this.driver.refuseNextReplyToken())
  }
}

const accepted = (accessToken: string) => (c: RecordedCall) => c.status === 200 && sentWith(c, accessToken)

/** A LINE Official Account; the webhook is per account and signed with its channel secret. */
export const line: ChannelConnector<LineChat> = ({ api, request, agentId }) =>
  step('Connect a LINE Official Account', async () => {
    const channelSecret = unique('line-secret')
    const accessToken = unique('line-token')
    const account = await connectLine(api, channelSecret, accessToken)
    await routeToAgent(api, account.id, agentId)
    const externals = new FakeExternals(request)

    return {
      chatWith(customerName, { profileName } = {}) {
        const userId = `U${digits(32)}`
        // LINE shares a display name only with an account the person added as a friend (404 otherwise).
        let stopAnswering: (() => Promise<void>) | undefined
        const answerProfile = async (name?: string) => {
          await stopAnswering?.()
          stopAnswering = await externals.respond(name
            ? { provider: 'line', action: userId, status: 200, body: { userId, displayName: name } }
            : { provider: 'line', action: userId, status: 404, body: { message: 'Not found' } })
        }
        let answering: Promise<void> | undefined
        const firstProfile = () => (answering ??= answerProfile(profileName))
        // Each message carries a reply token; the next one is known ahead so a test can have LINE refuse it.
        const replyTokens: string[] = []
        let nextReplyToken = unique('line-reply')

        const sent = async (): Promise<LineSent[]> => {
          const pushes = (await externals.calls('line', 'push', { contains: userId }))
            .filter(accepted(accessToken))
            .filter((c) => (c.body as LinePush).to === userId)
            .map((c) => ({ at: c.at, via: 'push' as const, body: c.body as LineMessages }))
          const replies = (await externals.calls('line', 'reply', { contains: 'line-reply' }))
            .filter(accepted(accessToken))
            .filter((c) => replyTokens.includes((c.body as LineReply).replyToken))
            .map((c) => ({ at: c.at, via: 'reply' as const, body: c.body as LineMessages }))
          return [...pushes, ...replies]
            .sort((a, b) => a.at.localeCompare(b.at))
            .flatMap(({ via, body }) => body.messages.map((m) => ({ via, text: m.text ?? '' })))
        }

        return new LineChat(customerName, {
          deliver: async (text) => {
            await firstProfile()
            const replyToken = nextReplyToken
            replyTokens.push(replyToken)
            nextReplyToken = unique('line-reply')
            const json = JSON.stringify({
              destination: account.external_account_id,
              events: [{
                type: 'message',
                mode: 'active',
                timestamp: Date.now(),
                source: { type: 'user', userId },
                webhookEventId: unique('ev'),
                replyToken,
                message: { type: 'text', id: digits(14), text },
              }],
            })
            await postWebhook(request, `/webhooks/line/${account.id}`, { json }, {
              'x-line-signature': hmac('sha256', channelSecret, json).toString('base64'),
            })
          },
          sent,
          unnamedLabel: `Line user ${userId.slice(0, 8)}`,
          answerProfile: async (name) => { await firstProfile(); await answerProfile(name) },
          refuseNextReplyToken: async () => {
            await externals.fail({ provider: 'line', action: 'reply', contains: nextReplyToken, times: 1,
              status: 400, body: { message: 'Invalid reply token' } })
          },
        })
      },
    }
  })
