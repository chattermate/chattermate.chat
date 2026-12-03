import type { APIRequestContext } from '@playwright/test'
import { installSlack, listChannelAccounts, routeToAgent, setSlackDmThreads, type ChannelAccount } from '../api/channels'
import type { ApiClient } from '../api/client'
import { env } from '../env'
import { FakeExternals } from '../fakes/externals'
import { unique } from '../support/ids'
import { step } from '../support/step'
import { Chat, digits, hmac, postWebhook, sentWith, type ChannelConnector, type ConnectContext } from './chat'

interface OAuthAnswer { team: { id: string }; access_token: string }
interface SlackPost { channel: string; text: string; thread_ts?: string; ts?: string }

/** The "typing…" placeholder the backend posts and then edits into the reply. */
const TYPING_PLACEHOLDER = '_typing…_'

/** Slack's v0 request signature over `v0:<timestamp>:<body>`. */
export function slackSignature(json: string, timestamp: string): string {
  return `v0=${hmac('sha256', env.channelSecrets.slack, `v0:${timestamp}:${json}`).toString('hex')}`
}

export interface SlackWorkspace {
  account: ChannelAccount
  teamId: string
  botToken: string
}

/**
 * Installs the Slack app in a fresh workspace through the OAuth flow. With
 * `oldScopes` the workspace grants only what the app asked for before it
 * followed channel threads, as one connected before that release did.
 */
export async function installSlackWorkspace(api: ApiClient, request: APIRequestContext,
  { oldScopes = false }: { oldScopes?: boolean } = {}): Promise<SlackWorkspace> {
  const externals = new FakeExternals(request)
  const code = unique(oldScopes ? 'slack-code-old-scopes' : 'slack-code')
  await installSlack(api, code)
  // The workspace is whatever Slack answered the code exchange with.
  const exchange = (await externals.calls('slack', 'oauth.v2.access', { contains: code }))[0]
  const answer = exchange?.response as OAuthAnswer | undefined
  const account = (await listChannelAccounts(api)).find((a) => a.channel_type === 'slack' && a.external_account_id === answer?.team.id)
  if (!answer || !account) throw new Error(`no Slack account after the OAuth callback for code ${code}`)
  return { account, teamId: answer.team.id, botToken: answer.access_token }
}

/** The bot's own Slack user, as the fake's oauth.v2.access names it. */
const BOT_USER = 'U0E2EBOT'

/** A Slack message timestamp `secondsAgo` before now. */
const slackTs = (secondsAgo = 0): string => `${Math.floor(Date.now() / 1000) - secondsAgo}.${digits(6)}`

/** Delivers one Events API callback, signed the way Slack signs it. */
async function deliverEvent(request: APIRequestContext, teamId: string, event: Record<string, unknown>): Promise<void> {
  const json = JSON.stringify({ type: 'event_callback', team_id: teamId, event_id: `Ev${digits(10)}`, event })
  const timestamp = String(Math.floor(Date.now() / 1000))
  await postWebhook(request, '/webhooks/slack', { json }, { 'x-slack-request-timestamp': timestamp, 'x-slack-signature': slackSignature(json, timestamp) })
}

/** Delivers one DM from `user` the way Slack's Events API does; returns its ts. */
async function deliverDm(request: APIRequestContext, teamId: string, dm: { channel: string; user: string },
  text: string, threadTs?: string): Promise<string> {
  const ts = slackTs()
  await deliverEvent(request, teamId, { type: 'message', channel_type: 'im', channel: dm.channel, user: dm.user, text, ts, ...(threadTs ? { thread_ts: threadTs } : {}) })
  return ts
}

/** What the bot posted in `channel` with `botToken`, with the thread each sits in. A reply
 *  is a "typing…" placeholder edited by chat.update, which names only the message — so
 *  edits find their thread through the post they changed. */
async function botPosts(request: APIRequestContext, channel: string, botToken: string): Promise<{ text: string; threadTs?: string }[]> {
  const calls = (await new FakeExternals(request).calls('slack', undefined, { contains: channel }))
    .filter((c) => c.status === 200 && sentWith(c, botToken))
  const threadOf = new Map<string, string | undefined>()
  const texts = new Map<string, { text: string; threadTs?: string }>()
  for (const call of calls) {
    const body = call.body as SlackPost
    if (body.channel !== channel) continue
    if (call.action === 'chat.postMessage') {
      const ts = String((call.response as { ts?: string } | undefined)?.ts ?? '')
      threadOf.set(ts, body.thread_ts)
      texts.set(ts, { text: body.text, threadTs: body.thread_ts })
    } else if (call.action === 'chat.update' && body.ts && texts.has(body.ts)) {
      texts.set(body.ts, { text: body.text, threadTs: threadOf.get(body.ts) })
    }
  }
  return [...texts.values()].filter((p) => p.text !== TYPING_PLACEHOLDER)
}

/** A Slack workspace installed through the OAuth flow; customers DM the bot. */
export const slack: ChannelConnector = ({ api, request, agentId }) =>
  step('Install the Slack app in a workspace', async () => {
    const { account, teamId, botToken } = await installSlackWorkspace(api, request)
    await routeToAgent(api, account.id, agentId)
    const externals = new FakeExternals(request)

    return {
      chatWith(customerName) {
        const dm = { user: `U${digits(10)}`, channel: `D${digits(10)}` }
        const channel = dm.channel
        return new Chat('Slack', customerName, async (text) => {
          await deliverDm(request, teamId, dm, text)
        }, async () => (await externals.calls('slack', undefined, { contains: channel }))
          // A reply is the placeholder edited by chat.update, or a fresh chat.postMessage,
          // sent with this workspace's bot token.
          .filter((c) => (c.action === 'chat.update' || c.action === 'chat.postMessage') && c.status === 200 && sentWith(c, botToken))
          .map((c) => c.body as SlackPost)
          .filter((b) => b.channel === channel && b.text !== TYPING_PLACEHOLDER)
          .map((b) => b.text))
      },
    }
  })

/** One request a customer started with a top-level DM: the thread it opened. */
export interface SlackRequest {
  readonly ts: string
}

/**
 * A customer's DM with the bot in a workspace that answers each top-level DM in
 * its own thread. `ask` starts a request; `replyIn` continues one in its thread.
 */
export class SlackThreadedDm {
  private readonly request: APIRequestContext
  private readonly teamId: string
  private readonly botToken: string
  private readonly customerName: string
  private readonly dm = { user: `U${digits(10)}`, channel: `D${digits(10)}` }

  constructor(request: APIRequestContext, workspace: SlackWorkspace, customerName: string) {
    this.request = request
    this.teamId = workspace.teamId
    this.botToken = workspace.botToken
    this.customerName = customerName
  }

  ask(text: string): Promise<SlackRequest> {
    return step(`${this.customerName} DMs "${text}" on Slack`, async () =>
      ({ ts: await deliverDm(this.request, this.teamId, this.dm, text) }))
  }

  replyIn(thread: SlackRequest, text: string): Promise<void> {
    return step(`${this.customerName} replies "${text}" in the thread`, async () => {
      await deliverDm(this.request, this.teamId, this.dm, text, thread.ts)
    })
  }

  /** What the business posted into `thread`, oldest first. */
  async thread(thread: SlackRequest): Promise<string[]> {
    return (await this.posts()).filter((p) => p.threadTs === thread.ts).map((p) => p.text)
  }

  /** What the business posted straight into the DM, outside any thread. */
  async outsideThreads(): Promise<string[]> {
    return (await this.posts()).filter((p) => !p.threadTs).map((p) => p.text)
  }

  private posts(): Promise<{ text: string; threadTs?: string }[]> {
    return botPosts(this.request, this.dm.channel, this.botToken)
  }
}

/** A Slack workspace that threads each top-level DM, routed to the test agent. */
export function threadedSlackWorkspace({ api, request, agentId }: ConnectContext): Promise<SlackWorkspace> {
  return step('Install a Slack workspace that threads each DM', async () => {
    const workspace = await installSlackWorkspace(api, request)
    await routeToAgent(api, workspace.account.id, agentId)
    await setSlackDmThreads(api, workspace.account.id, true)
    return workspace
  })
}

/** Someone in a Slack workspace. */
export interface SlackPerson {
  readonly id: string
  readonly name: string
}

/** A person whose name Slack's users.info gives. */
export async function slackPerson(request: APIRequestContext, name: string): Promise<SlackPerson> {
  const person = { id: `U${digits(10)}`, name }
  await new FakeExternals(request).respond({ provider: 'slack', action: 'users.info', contains: person.id, status: 200,
    body: { ok: true, user: { id: person.id, real_name: name } } })
  return person
}

/**
 * A thread in a Slack channel the bot is in. People reply in it; the bot hears
 * a reply only once it was @mentioned in the thread.
 */
export class SlackChannelThread {
  /** The thread's opening message: its id in Slack. */
  readonly ts = slackTs(600)
  private readonly channel = `C${digits(10)}`
  private readonly request: APIRequestContext
  private readonly workspace: SlackWorkspace

  constructor(request: APIRequestContext, workspace: SlackWorkspace) {
    this.request = request
    this.workspace = workspace
  }

  /** What the thread said before anyone mentions the bot: what conversations.replies gives, opening message first. */
  saidBefore(messages: { by: SlackPerson; text: string }[]): Promise<void> {
    return step(`The Slack thread already holds ${messages.length} messages`, async () => {
      const [seconds] = this.ts.split('.')
      const replies = messages.map((m, i) => ({ type: 'message', user: m.by.id, text: m.text,
        ts: i === 0 ? this.ts : `${Number(seconds) + i * 10}.${digits(6)}`, thread_ts: this.ts }))
      await new FakeExternals(this.request).respond({ provider: 'slack', action: 'conversations.replies', contains: this.ts,
        status: 200, body: { ok: true, messages: replies, has_more: false } })
    })
  }

  /** `by` @mentions the bot in the thread. Slack sends it twice: as app_mention and as a channel message. */
  mention(by: SlackPerson, text: string): Promise<void> {
    return step(`${by.name} mentions the bot in the Slack thread: "${text}"`, async () => {
      const message = { channel: this.channel, user: by.id, text: `<@${BOT_USER}> ${text}`, ts: slackTs(), thread_ts: this.ts }
      await deliverEvent(this.request, this.workspace.teamId, { type: 'app_mention', ...message })
      await deliverEvent(this.request, this.workspace.teamId, { type: 'message', channel_type: 'channel', ...message })
    })
  }

  /** `by` replies in the thread without mentioning the bot. */
  reply(by: SlackPerson, text: string): Promise<void> {
    return step(`${by.name} replies in the Slack thread: "${text}"`, async () => {
      await deliverEvent(this.request, this.workspace.teamId, { type: 'message', channel_type: 'channel', channel: this.channel,
        user: by.id, text, ts: slackTs(), thread_ts: this.ts })
    })
  }

  /** What the bot posted in the thread, oldest first. */
  async botReplies(): Promise<string[]> {
    return (await botPosts(this.request, this.channel, this.workspace.botToken))
      .filter((p) => p.threadTs === this.ts).map((p) => p.text)
  }
}
