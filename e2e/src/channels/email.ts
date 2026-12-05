import { expect, type APIRequestContext } from '@playwright/test'
import type { ApiClient } from '../api/client'
import { connectEmail, emailStatus, listChannelAccounts, routeToAgent } from '../api/channels'
import { env } from '../env'
import { Mailbox, type Email } from '../fakes/mailbox'
import { unique } from '../support/ids'
import { step } from '../support/step'
import { postWebhook, type ChannelChat, type ChannelConnector } from './chat'

/** The subject the forwarding test goes out with, before its one-time code. */
const TEST_EMAIL_SUBJECT = 'ChatterMate forwarding test'

/** An email chat, plus what only email has: a subject line, and threads. */
export interface EmailChat extends ChannelChat {
  readonly address: string
  readonly subject: string
  /** Message-ID of the customer's latest email in this thread, which a threaded reply points back at. */
  readonly lastMessageId: string | undefined
  /** Message-ID of the customer's first email in this thread (the root every reply's References keeps). */
  readonly firstMessageId: string | undefined
  /** The business's emails in this thread, oldest first. */
  replyEmails(): Promise<Email[]>
  /** The same customer writing again about something else: a new email, a new thread. */
  newThread(subject: string): EmailChat
}

/** One email thread: what the customer's mail client knows about it. */
class EmailThread implements EmailChat {
  readonly address: string
  readonly subject: string
  private readonly customerName: string
  private readonly sentIds: string[] = []
  private readonly inbox: string
  private readonly mailbox: Mailbox
  private readonly post: (payload: Record<string, unknown>) => Promise<void>

  constructor(customerName: string, address: string, subject: string, inbox: string, mailbox: Mailbox,
    post: (payload: Record<string, unknown>) => Promise<void>) {
    this.customerName = customerName
    this.address = address
    this.subject = subject
    this.inbox = inbox
    this.mailbox = mailbox
    this.post = post
  }

  send(text: string): Promise<void> {
    return step(`${this.customerName} emails "${text}" (${this.subject})`, () => this.deliver(text))
  }

  async replies(): Promise<string[]> {
    return (await this.replyEmails()).map((m) => m.text.trim())
  }

  get lastMessageId(): string | undefined {
    return this.sentIds.at(-1)
  }

  get firstMessageId(): string | undefined {
    return this.sentIds[0]
  }

  /** Sent as this inbox: from its address, or from the platform's with Reply-To it. */
  async replyEmails(): Promise<Email[]> {
    return (await this.mailbox.messagesTo(this.address))
      .filter((m) => (m.from === this.inbox || m.replyTo.includes(this.inbox)) && m.subject === `Re: ${this.subject}`)
  }

  newThread(subject: string): EmailChat {
    return new EmailThread(this.customerName, this.address, subject, this.inbox, this.mailbox, this.post)
  }

  /**
   * The customer's email, as their mail client writes it: the first one carries
   * the subject; later ones are replies ("Re: …") to the business's latest
   * answer, quoting the thread in References.
   */
  private async deliver(text: string): Promise<void> {
    const messageId = `<${unique('msg')}@customer.example.com>`
    const answers = this.sentIds.length ? await this.replyEmails() : []
    const thread = [...this.sentIds, ...answers.map((m) => m.messageId)]
    const inReplyTo = answers.at(-1)?.messageId ?? this.sentIds.at(-1)
    const headers = [`Message-ID: ${messageId}`]
    if (inReplyTo) headers.push(`In-Reply-To: ${inReplyTo}`, `References: ${thread.join(' ')}`)
    this.sentIds.push(messageId)
    await this.post({
      from: `${this.customerName} <${this.address}>`,
      to: this.inbox,
      subject: this.sentIds.length > 1 ? `Re: ${this.subject}` : this.subject,
      text,
      message_id: messageId,
      headers: headers.join('\n'),
    })
  }
}

/** Path and query of an inbox's webhook URL (the per-account secret rides on ?token=). */
function webhookPath(webhookUrl: string | null | undefined): string {
  // postWebhook adds the /api/v1 prefix itself
  const url = new URL(webhookUrl ?? '', env.backendUrl)
  const start = url.pathname.indexOf('/webhooks/')
  if (start < 0 || !url.searchParams.get('token')) throw new Error(`not an email webhook URL: ${webhookUrl}`)
  return `${url.pathname.slice(start)}${url.search}`
}

/**
 * A support inbox fed by an inbound-parse webhook (the per-account URL carries a
 * secret token, there is no signature). Replies go out over SMTP into the stack's
 * Mailpit, where the customer's address collects them.
 */
export const email: ChannelConnector<EmailChat> = ({ api, request, agentId }) =>
  step('Connect a support inbox', async () => {
    const inbox = `${unique('support')}@e2e.example.com`
    const account = await connectEmail(api, inbox)
    await routeToAgent(api, account.id, agentId)
    const path = webhookPath(account.webhook_url)
    const mailbox = new Mailbox(request)
    const post = async (payload: Record<string, unknown>) => {
      await postWebhook(request, path, { json: JSON.stringify(payload) })
    }

    return {
      chatWith(customerName) {
        const address = `${unique('customer').toLowerCase()}@customer.example.com`
        return new EmailThread(customerName, address, `Question from ${customerName}`, inbox, mailbox, post)
      },
    }
  })

/**
 * The shop's mail provider forwarding the forwarding test (the email "Send test
 * email" sent to the support address) on to ChatterMate, through the inbox's
 * inbound-parse webhook, headers and all. `nth` picks an earlier test (1 = the
 * first sent); by default the latest.
 */
export async function forwardTestEmail(api: ApiClient, request: APIRequestContext, inboxAddress: string,
  { nth }: { nth?: number } = {}): Promise<void> {
  await step(`The mail provider forwards ChatterMate's test email from ${inboxAddress}`, async () => {
    const mailbox = new Mailbox(request)
    let tests: Email[] = []
    await expect.poll(async () => {
      tests = (await mailbox.messagesTo(inboxAddress)).filter((m) => m.subject.startsWith(TEST_EMAIL_SUBJECT))
      return tests.length
    }, { message: `the test email to ${inboxAddress}`, timeout: 15_000 }).toBeGreaterThanOrEqual(nth ?? 1)
    const test = nth ? tests[nth - 1] : tests.at(-1)!

    const account = (await listChannelAccounts(api)).find((a) => a.external_account_id === inboxAddress)
    if (!account) throw new Error(`no email inbox ${inboxAddress}`)
    const status = await emailStatus(api, String(account.id))
    await postWebhook(request, webhookPath(status.webhook_url), {
      json: JSON.stringify({
        from: `${test.fromName} <${test.from}>`,
        to: inboxAddress,
        subject: test.subject,
        text: test.text,
        headers: await mailbox.rawHeaders(test.id),
      }),
    })
  })
}
