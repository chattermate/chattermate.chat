// A recording stand-in for the third-party APIs the backend calls on its own:
// Telegram, Meta Graph (WhatsApp / Messenger / Instagram), Slack, LINE, SMS
// providers, HubSpot, Pipedrive, Jira, Shopify, TeamViewer (teamviewer.ts). The backend reaches it through the *_API_BASE overrides in
// .env.e2e (see backend/app/core/external_urls.py); each provider is a path prefix.
//
// Every request is recorded (method, path, query, headers, body, the answer) and
// answered like the provider would:
//   - the smallest success the adapter accepts, by default;
//   - the provider's own rejection when a payload breaks its published limits
//     (limits.ts), so a backend that drifts past a real limit fails here too;
//   - a scripted answer — a failure, or a reply for a provider with no built-in
//     answers — while one the test registered matches (PUT /__faults).
// Tests then assert on what the backend sent ("the bot replied on Telegram with …")
// and read values the provider would have learned, such as the webhook secret
// Telegram receives in setWebhook.
//
// Where a provider tells the backend who the account is, the answer is derived
// from what the test sent, so every test gets its own account:
//   Meta tokens `owns:<id>[,<id>…]:<anything>`   own those nodes (pages, numbers, IG
//                                              accounts). Graph refuses such a token a
//                                              node another token owns, and debug_token
//                                              reports its first id as the page
//   Meta tokens `…:app=<id>.<secret>:…`          were issued by the customer's own Meta
//                                              app: GET /app answers that id and checks
//                                              appsecret_proof against that secret (any
//                                              other token is ChatterMate's app). Like
//                                              Meta, debug_token only inspects a token
//                                              for the app that issued it
//   Meta POST /<number> {webhook_configuration}  verifies the override callback the way
//                                              Meta does — a GET with hub.verify_token
//                                              that must echo hub.challenge — before
//                                              accepting it
//   Meta GET /<node>       id = <node>
//   Meta oauth/access_token  WhatsApp Embedded Signup's code exchange: a code that is
//                           itself an `owns:` token comes back as the access token. A
//                           code the dialog below issued works once, and only with the
//                           redirect_uri it was issued for, as Meta's
//   Meta debug_token        also grants the token's last owned node as its WhatsApp
//                           Business Account (granular_scopes), as a signup's token is
//   Facebook dialog/oauth   (provider `facebook`, the dashboard's popup) a consent page
//                           whose Continue goes back to redirect_uri with the state and
//                           a code: for WhatsApp's signup (the URL carries `extras`) one
//                           owning a new number and its WhatsApp Business Account, else
//                           (Messenger's login) one owning a new Page. A browser with the
//                           cookie e2e_meta_owns=<ids> gets a code owning those instead
//                           (the person picked an existing number: `<number>,<waba>`).
//                           With the cookie e2e_meta_on_business_app=1 that number is
//                           one linked from the WhatsApp Business app (see below)
//                           With the cookie e2e_meta_cut_off=1 the page comes with
//                           Cross-Origin-Opener-Policy: same-origin, which cuts the
//                           popup off from the dashboard, as on some phones
//   Meta POST /<business>/system_user_access_tokens  (fetch_only, signed with
//                           appsecret_proof of ChatterMate's app) the business's own
//                           token. A business `biz.<number>.<waba>` (metaBusiness in
//                           src/channels/meta.ts) owns that number and account
//   Meta GET me/accounts    the token's owned nodes as Pages, each with a Page token
//   Meta GET /<waba>/phone_numbers  the token's other owned nodes, as the WABA's numbers
//   Meta GET /<number>?fields=is_on_biz_app,…  on the WhatsApp Business app only for a
//                           code the dialog issued as one (cookie above), as Meta's check
//                           of a number linked from the phone; otherwise a new number
//   LINE GET /info         userId derived from the channel access token
//   LINE POST /message/reply  a reply token works once: used again, LINE's 400
//                          "Invalid reply token"
//   Slack oauth.v2.access  team id and bot token derived from the OAuth code, and the
//                          scopes the ChatterMate app asks for (a code containing
//                          `old-scopes` grants those it asked for before #323)
//   HubSpot oauth/v1/token  an access token derived from the code; introspecting it
//                           (oauth/v1/access-tokens/<token>) gives a hub id from it
//   Pipedrive oauth/token   tokens derived from the code, and this fake as the
//                           company's api_domain; users/me gives a company id
//                           derived from the token
//   Jira authorize          consent granted at once: redirects to redirect_uri with a
//                           fresh code and the state; the token is derived from the
//                           code and accessible-resources gives a site derived from it
//   Shopify orders          the customer's order with the number they searched for
//                           (#1001 if none), shipped with a tracking number. In a
//                           shop named *-actions.myshopify.com an email-only search
//                           also finds #2001, not shipped yet, and orders take
//                           cancel, refund, address and discount-code mutations,
//                           which change them; a shop named *-noscope-* hasn't
//                           granted the write scopes
//
// A call's `action` is the provider's method (Telegram, Slack) or else the last
// non-empty path segment (`/Account/<id>/Message/` → `Message`).
//
// Control API (src/fakes/externals.ts):
//   GET    /__calls?provider=&action=&contains=&since=   recorded calls, oldest first;
//                                                        contains = substring of path or body
//   DELETE /__calls                                       forget every call
//   PUT    /__faults/:id   { provider, action?, contains?, status, body?, times? }
//   DELETE /__faults/:id
//   PUT    /__shopify/back-on-sale/:shop                  every item is on sale again
//   PUT    /__shopify/orders/:id                          a test places an order (phone, gateways, pending)
//   GET    /__shopify/orders/:id                          the order as the store has it now (tags, cancelled)
//                                                        at that shop (a restock)
//
// Run: node services/fake-externals/server.ts --port 14020

import { createHash, createHmac } from 'node:crypto'
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import { rejection } from './limits.ts'
import { teamviewer } from './teamviewer.ts'
import { catalog, CURRENCY, discounts, type CatalogProduct } from '../shopify-catalog.ts'

export interface RecordedCall {
  at: string
  provider: string
  /** Provider-level operation: Telegram/Slack method name, else the last path segment. */
  action: string
  method: string
  path: string
  query: Record<string, string>
  /** Lower-cased request headers — e.g. authorization, to tell which account sent it. */
  headers: Record<string, string>
  body: unknown
  /** HTTP status the fake answered with. */
  status: number
  /** What the fake answered — e.g. the message_id Telegram assigned. */
  response: unknown
}

export interface Fault {
  provider: string
  action?: string
  /** Only calls whose path, query or body contains this — scope a fault to one test's account or customer. */
  contains?: string
  status: number
  body?: unknown
  /** How many matching calls fail; omitted = until the fault is deleted. */
  times?: number
}

const MAX_CALLS = 5000
const calls: RecordedCall[] = []
const faults = new Map<string, Fault>()
/** Every node some `owns:` token has claimed — what other tokens are refused. */
const claimed = new Set<string>()
// WABA id -> the message templates created on it
const messageTemplates = new Map<string, Array<Record<string, unknown>>>()
// Codes Facebook's dialog issued: the redirect_uri each is bound to, and whether it was exchanged
const dialogCodes = new Map<string, { redirect: string; spent: boolean }>()
// LINE reply tokens already answered with — LINE takes each one once
const usedReplyTokens = new Set<string>()
let counter = 0
// What Slack grants at install: the scopes the app asks for (OAUTH_SCOPES in
// backend/app/channels/slack.py). Asking for more there without granting it here
// makes every e2e workspace look like it must reconnect.
const SLACK_SCOPES = 'app_mentions:read,chat:write,im:history,users:read,channels:history,groups:history,assistant:write'
const SLACK_SCOPES_BEFORE_THREADS = 'app_mentions:read,chat:write,im:history,users:read'

class HttpError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function send(res: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}) {
  if (status === 204) {
    res.writeHead(status, headers)
    res.end()
    return
  }
  // A page for a browser (Facebook's dialog), not an API answer
  if (typeof body === 'string' && headers['content-type']?.startsWith('text/html')) {
    res.writeHead(status, headers)
    res.end(body)
    return
  }
  res.writeHead(status, { 'content-type': 'application/json', ...headers })
  res.end(JSON.stringify(body))
}

async function readRaw(req: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = []
  for await (const chunk of req) chunks.push(chunk as Buffer)
  return Buffer.concat(chunks).toString('utf8')
}

function parseBody(raw: string, contentType: string): unknown {
  if (!raw) return null
  if (contentType.includes('application/x-www-form-urlencoded')) return Object.fromEntries(new URLSearchParams(raw))
  try {
    return JSON.parse(raw)
  } catch {
    return raw
  }
}

function digest(value: string): string {
  return createHash('sha256').update(value).digest('hex')
}

/** A stable numeric id per bot token, so reconnecting the same token finds the same bot. */
function botIdFor(token: string): number {
  return parseInt(digest(token).slice(0, 10), 16)
}

function bearer(headers: Record<string, string>): string {
  return (headers.authorization ?? '').replace(/^Bearer\s+/i, '')
}

// ---------- per-provider answers ----------

export interface Call {
  provider: string
  /** Where the backend reached this fake, e.g. http://127.0.0.1:14020. */
  origin: string
  action: string
  method: string
  url: URL
  headers: Record<string, string>
  body: Record<string, unknown> | null
}

export interface Answer {
  status: number
  body: unknown
  headers?: Record<string, string>
}

const ok = (body: unknown): Answer => ({ status: 200, body })

function telegram(action: string, token: string, body: Record<string, unknown> | null): Answer {
  switch (action) {
    case 'getMe': {
      const id = botIdFor(token)
      return ok({ ok: true, result: { id, is_bot: true, first_name: 'E2E Bot', username: `e2e_bot_${id}` } })
    }
    case 'sendMessage':
    case 'sendPhoto':
    case 'sendVideo':
    case 'sendAnimation':
    case 'sendDocument':
      return ok({ ok: true, result: { message_id: counter, date: Math.floor(Date.now() / 1000), chat: { id: body?.chat_id }, text: body?.text } })
    default:
      // setWebhook, deleteWebhook, sendChatAction, answerCallbackQuery, editMessageReplyMarkup, …
      return ok({ ok: true, result: true })
  }
}

/** The node ids a Meta token owns, or null for a token that makes no claim. */
function ownedNodes(token: string): string[] | null {
  const match = /^owns:([^:]+):/.exec(token)
  if (!match) return null
  const nodes = match[1].split(',')
  for (const node of nodes) claimed.add(node)
  return nodes
}

function graphError(message: string, code = 100): Answer {
  return { status: 400, body: { error: { message, type: 'OAuthException', code, fbtrace_id: 'e2e' } } }
}

/** ChatterMate's own Meta app; its secret mirrors META_APP_SECRET in .env.e2e. */
const CHATTERMATE_APP = { id: 'e2e-chattermate-app', secret: 'e2e-meta-app-secret' }

/** The Meta app that issued a token. */
function appOf(token: string): { id: string; secret: string } {
  const match = /:app=([^.:]+)\.([^:]+)/.exec(token)
  return match ? { id: match[1], secret: match[2] } : CHATTERMATE_APP
}

/** Meta checks an override callback before taking it: the GET must echo the challenge. */
async function overrideCallback(config: Record<string, unknown>): Promise<Answer> {
  const uri = String(config.override_callback_uri ?? '')
  if (!uri) return ok({ success: true }) // back to the app's own callback
  const challenge = `e2e-challenge-${counter}`
  const query = new URLSearchParams({ 'hub.mode': 'subscribe', 'hub.verify_token': String(config.verify_token ?? ''), 'hub.challenge': challenge })
  const check = await fetch(`${uri}?${query}`, { signal: AbortSignal.timeout(5_000) }).catch(() => null)
  if (!check || (await check.text()) !== challenge) {
    return graphError('The callback URL or verify token couldn\'t be validated. Please verify the provided information or try again later.', 2200)
  }
  return ok({ success: true })
}

async function graph({ action, method, url, headers, body }: Call): Promise<Answer> {
  if (action === 'app' && method === 'GET') {
    const token = bearer(headers)
    const app = appOf(token)
    const proof = url.searchParams.get('appsecret_proof')
    if (proof !== null && proof !== createHmac('sha256', app.secret).update(token).digest('hex')) {
      return graphError('Invalid appsecret_proof provided in the API argument')
    }
    return ok({ id: app.id, name: `E2E app ${app.id}` })
  }
  if (action === 'access_token') {
    const code = url.searchParams.get('code') ?? ''
    const issued = dialogCodes.get(code)
    if (issued) {
      if (issued.spent) return graphError('This authorization code has been used.')
      if ((url.searchParams.get('redirect_uri') ?? '') !== issued.redirect) {
        return graphError('Error validating verification code. Please make sure your redirect_uri is identical to the one you used in the OAuth dialog request')
      }
      issued.spent = true
    }
    return ownedNodes(code) ? ok({ access_token: code, token_type: 'bearer' }) : graphError('Invalid verification code format.')
  }
  if (action === 'debug_token') {
    const input = url.searchParams.get('input_token') ?? ''
    if (bearer(headers).split('|')[0] !== appOf(input).id) {
      return graphError('(#100) The App_id in the input_token did not match the Viewing App')
    }
    const inspected = ownedNodes(input)
    const granularScopes = inspected ? [{ scope: 'whatsapp_business_management', target_ids: [inspected.at(-1)] }] : []
    return ok({ data: { is_valid: Boolean(inspected), type: 'PAGE', profile_id: inspected?.[0] ?? '', granular_scopes: granularScopes } })
  }
  if (action === 'system_user_access_tokens' && method === 'POST') {
    const token = bearer(headers)
    if (body?.appsecret_proof !== createHmac('sha256', CHATTERMATE_APP.secret).update(token).digest('hex')) {
      return graphError('Invalid appsecret_proof provided in the API argument')
    }
    const business = url.pathname.split('/').filter(Boolean)[2] ?? ''
    const owns = /^biz\.(\d+)\.(\d+)$/.exec(business)
    if (!owns || body?.fetch_only !== true) return graphError('(#33) This object does not exist or does not support this action', 33)
    return ok({ access_token: `owns:${owns[1]},${owns[2]}:business` })
  }
  // `/<provider>/v21.0/<node>[/<edge>]`. A token can't reach a page, number or IG
  // account another token owns; anything unclaimed (a customer's PSID, `me`) is fine.
  const owned = ownedNodes(bearer(headers))
  const node = url.pathname.split('/').filter(Boolean)[2] ?? ''
  if (owned && claimed.has(node) && !owned.includes(node)) {
    return graphError(`Unsupported request - object with ID '${node}' does not exist, cannot be loaded due to missing permissions, or does not support this operation`)
  }
  // The Pages a login granted, as Facebook Login for Business lists them
  if (method === 'GET' && action === 'accounts' && node === 'me' && owned) {
    return ok({ data: owned.map((id) => ({ id, name: `E2E Page ${id}`, access_token: `owns:${id}:page` })) })
  }
  if (method === 'GET' && action === 'phone_numbers' && owned) {
    const numbers = owned.filter((id) => id !== node)
    return ok({ data: numbers.map((id) => ({ id, display_phone_number: `+${id}`, verified_name: `E2E ${id}` })) })
  }
  // A WhatsApp Business Account's message templates: the fake approves each at once
  if (action === 'message_templates') {
    const templates = messageTemplates.get(node) ?? []
    if (method === 'GET') return ok({ data: templates })
    const template = { id: `tmpl_${counter}`, name: body?.name, language: body?.language, category: body?.category,
      components: body?.components, status: 'APPROVED' }
    remember(messageTemplates, node, [...templates.filter((t) => t.name !== template.name), template])
    return ok({ id: template.id, status: 'APPROVED', category: body?.category })
  }
  // A number's status, and Meta's check that it is also on the WhatsApp Business app
  const fields = (url.searchParams.get('fields') ?? '').split(',')
  if (method === 'GET' && (fields.includes('messaging_limit_tier') || fields.includes('is_on_biz_app'))) {
    const onApp = bearer(headers).endsWith(ON_BUSINESS_APP)
    return ok({
      id: node,
      ...(fields.includes('messaging_limit_tier') ? { messaging_limit_tier: 'TIER_1K' } : {}),
      ...(fields.includes('is_on_biz_app') ? { is_on_biz_app: onApp, platform_type: onApp ? 'CLOUD_API' : 'NOT_APPLICABLE' } : {}),
    })
  }
  const webhookConfiguration = body?.webhook_configuration
  if (method === 'POST' && webhookConfiguration && typeof webhookConfiguration === 'object') {
    return overrideCallback(webhookConfiguration as Record<string, unknown>)
  }
  if (method !== 'GET') {
    return ok({ messages: [{ id: `wamid.e2e.${counter}` }], message_id: `m_e2e_${counter}`, recipient_id: body?.recipient ?? null, success: true })
  }
  return ok({ id: action, name: `E2E ${action}`, username: `e2e_${action}`, data: [] })
}

function answer(call: Call): Answer | Promise<Answer> {
  const { provider, action, body } = call
  switch (provider) {
    case 'graph':
    case 'graph-instagram':
      return graph(call)
    case 'facebook':
      return facebookDialog(call)
    case 'slack':
      if (action === 'oauth.v2.access') {
        const code = String(body?.code ?? '')
        const scope = code.includes('old-scopes') ? SLACK_SCOPES_BEFORE_THREADS : SLACK_SCOPES
        return ok({ ok: true, access_token: `xoxb-e2e-${digest(code).slice(0, 12)}`, bot_user_id: 'U0E2EBOT', scope, team: { id: `T${digest(code).slice(0, 10).toUpperCase()}`, name: 'E2E Workspace' } })
      }
      return ok({ ok: true, ts: `${Math.floor(Date.now() / 1000)}.${String(counter).padStart(6, '0')}`, channel: body?.channel ?? 'C0E2E' })
    case 'line':
      return line(call)
    case 'twilio':
      return ok({ sid: `SM${String(counter).padStart(32, '0')}`, status: 'queued' })
    case 'plivo':
      return ok({ message_uuid: [`e2e-${counter}`], api_id: `e2e-${counter}` })
    case 'hubspot':
      return hubspot(call)
    case 'pipedrive-oauth':
      return pipedriveOauth(call)
    case 'pipedrive':
      return pipedrive(call)
    case 'jira-auth':
      return jiraAuth(call)
    case 'jira':
      return jira(call)
    case 'shopify':
      return shopify(call)
    case 'teamviewer':
      return teamviewer(call)
    default:
      return ok({})
  }
}

const escapeHtml = (text: string) =>
  text.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/** A browser cookie's value, as the dashboard's test set it. */
const cookie = (headers: Call['headers'], name: string): string | null =>
  new RegExp(`(?:^|;\\s*)${name}=([^;]*)`).exec(headers.cookie ?? '')?.[1] ?? null

/** Ends a code the dialog issued for a number linked from the WhatsApp Business app */
const ON_BUSINESS_APP = '-business-app'

/** Facebook's login dialog: a consent page whose Continue goes back with a code for what was set up. */
function facebookDialog({ url, headers }: Call): Answer {
  const redirect = url.searchParams.get('redirect_uri') ?? ''
  if (!/^https?:\/\//.test(redirect)) return { status: 400, body: { error: { message: 'redirect_uri is required' } } }
  // Only WhatsApp's Embedded Signup carries `extras`; Messenger's login connects a Page
  const whatsApp = url.searchParams.has('extras')
  const id = `${Date.now()}${String(counter).padStart(4, '0')}`
  // A number, then its WhatsApp Business Account, as metaToken (src/channels/meta.ts) orders them
  const nodes = decodeURIComponent(cookie(headers, 'e2e_meta_owns') ?? '') || (whatsApp ? `${id}1,${id}2` : `${id}3`)
  const onApp = whatsApp && cookie(headers, 'e2e_meta_on_business_app') === '1'
  const code = `owns:${nodes}:signup${onApp ? ON_BUSINESS_APP : ''}`
  remember(dialogCodes, code, { redirect, spent: false })
  const back = new URL(redirect)
  back.searchParams.set('code', code)
  back.searchParams.set('state', url.searchParams.get('state') ?? '')
  const cutOff = cookie(headers, 'e2e_meta_cut_off') === '1'
  const page = '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
    + `<title>Facebook</title></head><body><h1>Connect your ${whatsApp ? 'WhatsApp number' : 'Facebook Page'} to ChatterMate</h1>`
    + `<a href="${escapeHtml(back.toString())}">Continue</a></body></html>`
  return {
    status: 200,
    body: page,
    headers: { 'content-type': 'text/html; charset=utf-8', ...(cutOff ? { 'cross-origin-opener-policy': 'same-origin' } : {}) },
  }
}

// GET /info is the bot's own profile; a reply token answers once; everything
// else (push, webhook endpoint) answers an empty 200.
function line({ action, headers, body }: Call): Answer {
  if (action === 'info') return ok({ userId: `U${digest(bearer(headers)).slice(0, 32)}`, displayName: 'E2E LINE Bot', basicId: '@e2e' })
  if (action === 'reply') {
    const token = String(body?.replyToken ?? '')
    if (!token || usedReplyTokens.has(token)) return { status: 400, body: { message: 'Invalid reply token' } }
    usedReplyTokens.add(token)
  }
  return ok({})
}

function hubspot({ method, url, body }: Call): Answer {
  const path = url.pathname
  if (path.endsWith('/oauth/v1/token')) {
    const seed = String(body?.code ?? body?.refresh_token ?? '')
    return ok({ access_token: `hs-${digest(seed).slice(0, 16)}`, refresh_token: `hs-refresh-${digest(seed).slice(0, 8)}`, expires_in: 1800, token_type: 'bearer' })
  }
  const introspected = /\/oauth\/v1\/access-tokens\/([^/]+)$/.exec(path)
  if (introspected) return ok({ hub_id: parseInt(digest(introspected[1]).slice(0, 7), 16), hub_domain: 'e2e.hubspot.com', token: introspected[1] })
  if (path.endsWith('/contacts/batch/upsert')) return ok({ status: 'COMPLETE', results: [{ id: String(counter), new: true }] })
  return ok(method === 'GET' ? { results: [] } : { id: String(counter) })
}

/** Insert-ordered, so the oldest entry goes first once a map outgrows `max`. */
function remember<V>(map: Map<string, V>, key: string, value: V, max = 1000) {
  map.set(key, value)
  if (map.size > max) map.delete(map.keys().next().value as string)
}

// Pipedrive: OAuth on pipedrive-oauth (oauth.pipedrive.com); the API on the
// company's own host, which the token response names — here, this fake.

/** Consent granted at once: back to the app with a fresh code and the state. */
function consentRedirect(url: URL): Answer {
  const redirect = url.searchParams.get('redirect_uri')
  if (!redirect) return { status: 400, body: { error: 'invalid_request', error_description: 'redirect_uri is required' } }
  const back = new URL(redirect)
  back.searchParams.set('code', `code-${counter}`)
  back.searchParams.set('state', url.searchParams.get('state') ?? '')
  return { status: 302, body: {}, headers: { location: back.toString() } }
}

function pipedriveOauth({ action, url, origin, body }: Call): Answer {
  if (action === 'authorize') return consentRedirect(url)
  if (action === 'revoke') return ok({})
  const seed = String(body?.code ?? body?.refresh_token ?? '')
  return ok({
    access_token: `pd-${digest(seed).slice(0, 16)}`, refresh_token: `pd-refresh-${digest(seed).slice(0, 8)}`,
    token_type: 'Bearer', expires_in: 3600, scope: 'base,contacts:full,leads:full', api_domain: `${origin}/pipedrive`,
  })
}

function pipedrive({ method, url, headers, body }: Call): Answer {
  const path = url.pathname.replace(/^\/pipedrive/, '')
  if (path === '/api/v1/users/me') {
    return ok({ success: true, data: { id: 1, company_id: parseInt(digest(bearer(headers)).slice(0, 7), 16), company_name: 'E2E Pipedrive Co' } })
  }
  // Nothing exists yet: searches find nobody, and every create gets a fresh id.
  if (path.endsWith('/search')) return ok({ success: true, data: { items: [] } })
  if (path === '/api/v1/leads' && method === 'GET') return ok({ success: true, data: [] })
  if (method === 'POST' && path === '/api/v1/leads') return ok({ success: true, data: { id: `00000000-0000-4000-8000-${String(counter).padStart(12, '0')}`, title: body?.title } })
  if (method === 'POST' || method === 'PATCH') return ok({ success: true, data: { id: counter, ...(body ?? {}) } })
  return { status: 404, body: { success: false, error: `e2e fake has no answer for ${method} ${path}` } }
}

// Jira Cloud: OAuth on jira-auth (auth.atlassian.com), the REST API on jira (api.atlassian.com).

function jiraAuth({ action, url, body }: Call): Answer {
  if (action === 'authorize') return consentRedirect(url)
  // oauth/token, for both the code grant and a refresh.
  const seed = String(body?.code ?? body?.refresh_token ?? '')
  return ok({ access_token: `jira-${digest(seed).slice(0, 16)}`, refresh_token: `jira-refresh-${digest(seed).slice(0, 8)}`, token_type: 'Bearer', expires_in: 3600, scope: 'read:jira-work write:jira-work read:jira-user offline_access' })
}

const JIRA_PRIORITIES = ['Highest', 'High', 'Medium', 'Low', 'Lowest'].map((name, i) => ({ id: String(i + 1), name }))
const JIRA_ISSUE_TYPES = [
  { id: '10001', name: 'Task', subtask: false, description: 'A small, distinct piece of work.' },
  { id: '10002', name: 'Sub-task', subtask: true, description: 'A part of a task.' },
]
const jiraIssues = new Map<string, { key: string; fields: Record<string, unknown> }>()

function jiraNotFound(message: string): Answer {
  return { status: 404, body: { errorMessages: [message], errors: {} } }
}

function jira({ method, url, headers, body }: Call): Answer {
  if (url.pathname.endsWith('/oauth/token/accessible-resources')) {
    const site = digest(bearer(headers)).slice(0, 12)
    return ok([{ id: `cloud-${site}`, url: `https://e2e-${site}.atlassian.net`, name: `e2e-${site}`, scopes: ['read:jira-work', 'write:jira-work'], avatarUrl: '' }])
  }
  // /jira/ex/jira/<cloud id>/rest/api/3/<resource>
  const resource = /\/ex\/jira\/[^/]+\/rest\/api\/3\/(.+)$/.exec(url.pathname)?.[1] ?? ''
  if (resource === 'project') return ok([{ id: '10000', key: 'SUP', name: 'Support' }])
  if (resource.startsWith('project/')) return ok({ id: '10000', key: resource.slice('project/'.length), name: 'Support', issueTypes: JIRA_ISSUE_TYPES })
  if (resource === 'priority') return ok(JIRA_PRIORITIES)
  if (resource === 'issue/createmeta') {
    return ok({ projects: [{ key: url.searchParams.get('projectKeys'), issuetypes: [{ id: url.searchParams.get('issuetypeIds'), fields: { summary: {}, description: {}, priority: {} } }] }] })
  }
  if (resource === 'issue' && method === 'POST') {
    const fields = (body?.fields ?? {}) as { project?: { key?: string } }
    const key = `${fields.project?.key ?? 'SUP'}-${counter}`
    remember(jiraIssues, key, { key, fields: { ...fields, status: { name: 'To Do' } } })
    return { status: 201, body: { id: String(counter), key, self: `${url.origin}${url.pathname}/${counter}` } }
  }
  const issueKey = /^issue\/([^/]+)$/.exec(resource)?.[1]
  if (issueKey) {
    const issue = jiraIssues.get(issueKey)
    if (!issue) return jiraNotFound('Issue does not exist or you do not have permission to see it.')
    if (method === 'PUT') {
      Object.assign(issue.fields, (body?.fields ?? {}) as Record<string, unknown>)
      return { status: 204, body: null }
    }
    return ok({ id: issueKey, ...issue })
  }
  return jiraNotFound(`e2e fake has no answer for ${method} ${resource}`)
}

// Shopify Admin API: /shopify/<shop>.myshopify.com/admin/...

interface ShopifyOrder {
  id: string
  number: string
  email: string
  /** What the order actions change (order numbers from 2000 haven't shipped) */
  shipped?: boolean
  cancelledAt?: string | null
  refunded?: number
  address?: Record<string, unknown>
  /** An order a test placed (PUT /__shopify/orders/<id>): the customer's number, how they pay */
  phone?: string | null
  gateways?: string[]
  /** Unpaid until delivery (cash on delivery) */
  pending?: boolean
  tags?: string[]
}
const shopifyOrders = new Map<string, ShopifyOrder>()
const ORDER_TOTAL = 45

function money(amount: string) {
  return { shopMoney: { amount, currencyCode: 'USD' } }
}

function shopifyOrder(email: string, number: string): ShopifyOrder {
  const id = String(parseInt(digest(`${email}#${number}`).slice(0, 8), 16))
  const known = shopifyOrders.get(id)
  if (known) return known
  const order = { id, number, email, shipped: !number.startsWith('2'), cancelledAt: null, refunded: 0 }
  remember(shopifyOrders, id, order)
  return order
}

function shopifyOrderNode(order: ShopifyOrder) {
  const shipped = order.shipped !== false
  const refunded = order.refunded ?? 0
  return {
    id: `gid://shopify/Order/${order.id}`,
    name: `#${order.number}`,
    email: order.email,
    phone: order.phone ?? null,
    tags: order.tags ?? [],
    paymentGatewayNames: order.gateways ?? ['shopify_payments'],
    statusPageUrl: `https://e2e.test/orders/${order.id}`,
    createdAt: '2026-10-01T10:00:00Z',
    processedAt: '2026-10-01T10:00:00Z',
    updatedAt: '2026-10-02T10:00:00Z',
    cancelledAt: order.cancelledAt ?? null,
    cancelReason: null,
    displayFinancialStatus: order.pending ? 'PENDING' : refunded >= ORDER_TOTAL ? 'REFUNDED' : refunded > 0 ? 'PARTIALLY_REFUNDED' : 'PAID',
    displayFulfillmentStatus: shipped ? 'FULFILLED' : 'UNFULFILLED',
    subtotalLineItemsQuantity: 1,
    currentSubtotalPriceSet: money('40.00'),
    currentTotalPriceSet: money('45.00'),
    originalTotalPriceSet: money('45.00'),
    customer: { id: `gid://shopify/Customer/${order.id}`, firstName: 'E2E', lastName: 'Customer', email: order.email, phone: order.phone ?? null },
    billingAddress: { phone: order.phone ?? null, countryCodeV2: 'US' },
    shippingAddress: { firstName: 'E2E', lastName: 'Customer', address1: '1 Test Street', address2: null, city: 'Testville', provinceCode: 'CA', zip: '94000', country: 'United States', countryCodeV2: 'US', phone: null, name: 'E2E Customer', ...(order.address ?? {}) },
    currencyCode: 'USD',
    presentmentCurrencyCode: 'USD',
    totalRefundedSet: money(refunded.toFixed(2)),
    transactions: refunded >= ORDER_TOTAL || order.pending ? [] : [{
      id: `gid://shopify/OrderTransaction/${order.id}`, kind: 'SALE', status: 'SUCCESS', gateway: 'shopify_payments',
      maximumRefundableV2: { amount: (ORDER_TOTAL - refunded).toFixed(2), currencyCode: 'USD' },
    }],
    fulfillments: !shipped ? [] : [{
      status: 'SUCCESS', displayStatus: 'IN_TRANSIT', estimatedDeliveryAt: '2026-11-20T00:00:00Z',
      trackingInfo: [{ company: 'UPS', number: `1ZE2E${order.id}`, url: `https://tracking.e2e.test/1ZE2E${order.id}` }],
      fulfillmentLineItems: { edges: [{ node: { quantity: 1 } }] },
    }],
    lineItems: { edges: [{ node: { id: `gid://shopify/LineItem/${order.id}`, title: 'E2E Mug', name: 'E2E Mug', quantity: 1, originalUnitPriceSet: money('40.00'), variant: { id: 'gid://shopify/ProductVariant/1', title: 'Default', sku: 'E2E-MUG', image: null } } }] },
  }
}

function shopifyProduct({ id, title, handle, variants, onOnlineStore }: CatalogProduct) {
  const sizes = variants.map((v) => v.size).filter((size): size is string => !!size)
  return {
    id: `gid://shopify/Product/${id}`,
    title,
    handle,
    publishedAt: onOnlineStore ? '2025-04-06T15:54:17Z' : null,
    description: title,
    productType: 'E2E',
    vendor: 'E2E',
    totalInventory: 5,
    tags: [],
    priceRangeV2: { minVariantPrice: { amount: '40.00', currencyCode: 'USD' }, maxVariantPrice: { amount: '40.00', currencyCode: 'USD' } },
    images: { edges: [] },
    tracksInventory: true,
    hasOnlyDefaultVariant: variants.length === 1,
    options: sizes.length ? [{ name: 'Size', values: sizes }] : [{ name: 'Title', values: ['Default Title'] }],
    variants: { edges: variants.map((v) => ({ node: {
      id: `gid://shopify/ProductVariant/${v.id}`, availableForSale: v.onSale, title: v.size ?? 'Default Title', price: '40.00',
      selectedOptions: [v.size ? { name: 'Size', value: v.size } : { name: 'Title', value: 'Default Title' }], image: null,
    } })) },
  }
}

const shopifyProducts = catalog.map(shopifyProduct)

const shopifyCollections = [
  { id: 'gid://shopify/Collection/10', title: 'E2E Drinkware', handle: 'e2e-drinkware', image: null, products: ['1'] },
  { id: 'gid://shopify/Collection/11', title: 'E2E Clothing', handle: 'e2e-clothing', image: null, products: ['2', '3'] },
]

/** `title:word*`: a word of the title starts so, for each one asked for. */
function titleMatches(title: string, search: unknown): boolean {
  const starts = [...String(search ?? '').matchAll(/title:([^\s*]+)\*/g)].map((m) => m[1].toLowerCase())
  return starts.every((start) => title.toLowerCase().split(' ').some((word) => word.startsWith(start)))
}

/** The products a search like `(id:1 OR id:2) AND (collection_id:10)` finds. */
function shopifyMembers(search: unknown) {
  const numbers = (field: string) => [...String(search ?? '').matchAll(new RegExp(`\\b${field}:(\\d+)`, 'g'))].map((m) => m[1])
  const ids = numbers('id')
  const collections = numbers('collection_id')
  const inside = shopifyCollections.filter((c) => collections.includes(c.id.split('/').at(-1) ?? '')).flatMap((c) => c.products)
  return { nodes: inside.filter((id) => !ids.length || ids.includes(id)).map((id) => ({ id: `gid://shopify/Product/${id}` })) }
}

/** A code as the Admin API gives it: off the whole order, for everyone, once each. */
function shopifyDiscountNode(code: unknown) {
  const discount = discounts.find((d) => d.code === String(code).toUpperCase())
  return discount ? { codeDiscount: {
    __typename: 'DiscountCodeBasic', status: discount.ended ? 'EXPIRED' : 'ACTIVE', endsAt: null, usageLimit: null, asyncUsageCount: 0,
    appliesOncePerCustomer: true, customerSelection: { __typename: 'DiscountCustomerAll' },
    customerGets: { items: { __typename: 'AllDiscountItems' }, value: { __typename: 'DiscountPercentage', percentage: discount.percent / 100 } },
    minimumRequirement: { greaterThanOrEqualToSubtotal: { amount: String(discount.minimumCents / 100) } },
  } } : null
}

// Shops whose items are all on sale again (PUT /__shopify/back-on-sale/:shop)
const backOnSale = new Set<string>()

/** A variant's node as the restock check reads it, with its product. */
function shopifyVariantNode(gid: string, shop: string) {
  const product = shopifyProducts.find((p) => p.variants.edges.some((e) => e.node.id === gid))
  const variant = product?.variants.edges.find((e) => e.node.id === gid)?.node
  if (!product || !variant) return null
  return {
    id: gid, title: variant.title, availableForSale: variant.availableForSale || backOnSale.has(shop),
    inventoryPolicy: 'DENY', inventoryQuantity: null, image: null,
    product: {
      id: product.id, title: product.title, handle: product.handle, publishedAt: product.publishedAt,
      onlineStoreUrl: product.publishedAt ? `https://${shop}/products/${product.handle}` : null,
      // Untracked: everyone waiting hears, not a few per unit
      tracksInventory: false, featuredMedia: null,
    },
  }
}

/** The test shop the call is for: /shopify/<shop>.myshopify.com/admin/... */
function shopOf(url: URL): string {
  return url.pathname.split('/').filter(Boolean)[1] ?? ''
}

const WRITE_SCOPES = ['read_orders', 'write_orders', 'write_discounts']

/** Order actions (store_orders in the enterprise backend): what they ask, and how the order changes. */
function shopifyOrderActions(query: string, variables: Record<string, unknown>, shop: string): Answer | null {
  const byGid = (gid: unknown) => shopifyOrders.get(String(gid ?? '').split('/').at(-1) ?? '')
  if (query.includes('query AppScopes')) {
    const scopes = shop.includes('-noscope-') ? ['read_orders'] : WRITE_SCOPES
    return ok({ data: { currentAppInstallation: { accessScopes: scopes.map((handle) => ({ handle })) } } })
  }
  if (query.includes('query OrderForActions') || query.includes('query OrderForMessages')) {
    const order = byGid(variables.id)
    return ok({ data: { order: order ? shopifyOrderNode(order) : null } })
  }
  if (query.includes('query FindOrder')) {
    const search = String(variables.query ?? '')
    const email = /email:(\S+)/.exec(search)?.[1] ?? ''
    const number = /name:(\S+)/.exec(search)?.[1] ?? ''
    const edges = email && number ? [{ node: shopifyOrderNode(shopifyOrder(email, number)) }] : []
    return ok({ data: { orders: { edges } } })
  }
  if (query.includes('query CustomerTotals')) {
    const email = /email:(\S+)/.exec(String(variables.query ?? ''))?.[1] ?? ''
    const node = { id: `gid://shopify/Customer/${digest(email).slice(0, 8)}`, email, createdAt: '2025-03-01T10:00:00Z',
                   numberOfOrders: '2', amountSpent: { amount: '90.00', currencyCode: 'USD' } }
    return ok({ data: { customers: { edges: email ? [{ node }] : [] } } })
  }
  const userErrors = (message: string) => [{ field: null, message, code: 'INVALID' }]
  if (query.includes('mutation CancelOrder')) {
    const order = byGid(variables.orderId)
    if (!order) return ok({ data: { orderCancel: { job: null, orderCancelUserErrors: userErrors('Order not found') } } })
    order.cancelledAt = new Date().toISOString()
    order.refunded = ORDER_TOTAL
    return ok({ data: { orderCancel: { job: { id: `gid://shopify/Job/${order.id}`, done: false }, orderCancelUserErrors: [] } } })
  }
  if (query.includes('mutation RefundOrder')) {
    const input = (variables.input ?? {}) as { orderId?: string; transactions?: { amount: string }[] }
    const order = byGid(input.orderId)
    const amount = (input.transactions ?? []).reduce((sum, t) => sum + Number(t.amount), 0)
    if (!order || amount <= 0 || (order.refunded ?? 0) + amount > ORDER_TOTAL + 0.001) {
      return ok({ data: { refundCreate: { refund: null, userErrors: userErrors('Refund amount exceeds the refundable amount') } } })
    }
    order.refunded = (order.refunded ?? 0) + amount
    return ok({ data: { refundCreate: { refund: { id: `gid://shopify/Refund/${order.id}${Math.round(order.refunded * 100)}`,
      totalRefundedSet: money(amount.toFixed(2)) }, userErrors: [] } } })
  }
  if (query.includes('mutation UpdateShippingAddress')) {
    const input = (variables.input ?? {}) as { id?: string; shippingAddress?: Record<string, string> }
    const order = byGid(input.id)
    if (!order) return ok({ data: { orderUpdate: { order: null, userErrors: userErrors('Order not found') } } })
    const { countryCode, ...rest } = input.shippingAddress ?? {}
    order.address = { ...rest, countryCodeV2: countryCode, country: countryCode }
    return ok({ data: { orderUpdate: { order: { id: input.id, shippingAddress: order.address }, userErrors: [] } } })
  }
  if (query.includes('mutation AddTags') || query.includes('mutation RemoveTags')) {
    const order = byGid(variables.id)
    const tags = Array.isArray(variables.tags) ? variables.tags.map(String) : []
    if (!order) return ok({ data: { tagsAdd: { userErrors: userErrors('Order not found') }, tagsRemove: { userErrors: userErrors('Order not found') } } })
    const adding = query.includes('mutation AddTags')
    order.tags = adding ? [...new Set([...(order.tags ?? []), ...tags])] : (order.tags ?? []).filter((t) => !tags.includes(t))
    return ok({ data: { [adding ? 'tagsAdd' : 'tagsRemove']: { userErrors: [] } } })
  }
  if (query.includes('query OrderUpdatesShop')) {
    return ok({ data: { shop: { name: 'E2E Store', ianaTimezone: 'UTC' } } })
  }
  if (query.includes('mutation CreateDiscountCode')) {
    return ok({ data: { discountCodeBasicCreate: { codeDiscountNode: { id: `gid://shopify/DiscountCodeNode/${counter}` }, userErrors: [] } } })
  }
  return null
}

function shopify({ action, body, url }: Call): Answer {
  if (action === 'access_token') {
    // Code grant, session/legacy-token exchange, or refresh grant; `expiring=1`
    // asks for an expiring offline token (1h access, 90d rotating refresh).
    const seed = String(body?.subject_token ?? body?.code ?? body?.refresh_token ?? '')
    const token = { access_token: `shpat_${digest(seed).slice(0, 24)}`, scope: 'read_orders,read_products' }
    if (String(body?.expiring) !== '1' && body?.grant_type !== 'refresh_token') return ok(token)
    return ok({ ...token, expires_in: 3600, refresh_token: `shprt_${digest(`refresh:${seed}`).slice(0, 24)}`, refresh_token_expires_in: 7776000 })
  }
  const query = String(body?.query ?? '')
  const variables = (body?.variables ?? {}) as Record<string, unknown>
  if (query.includes('query SearchOrders')) {
    // `email:<email>[ AND name:<number>]`, as the backend builds it.
    const search = String(variables.query ?? '')
    const email = /email:(\S+)/.exec(search)?.[1] ?? ''
    const named = /name:(\S+)/.exec(search)?.[1]
    // An order-actions shop also has an order that hasn't shipped, newest first
    const numbers = named ? [named] : shopOf(url).includes('-actions') ? ['2001', '1001'] : ['1001']
    const edges = email ? numbers.map((number) => ({ node: shopifyOrderNode(shopifyOrder(email, number)) })) : []
    return ok({ data: { orders: { edges, pageInfo: { hasNextPage: false, endCursor: null } } } })
  }
  const orderAction = shopifyOrderActions(query, variables, shopOf(url))
  if (orderAction) return orderAction
  if (query.includes('query ProductOptions')) {
    // The widget's product sheet, reading one product's options when it opens
    const product = shopifyProducts.find((p) => p.id === variables.id) ?? null
    const node = product && { ...product, variants: { ...product.variants, pageInfo: { hasNextPage: false } } }
    return ok({ data: { product: node } })
  }
  if (query.includes('query StockAlertProduct')) {
    // Back-in-stock sign-ups: the product's variants and which are sold out
    const product = shopifyProducts.find((p) => p.id === variables.id) ?? null
    return ok({ data: { product } })
  }
  if (query.includes('query StockAlertBrand')) {
    // The alert email's sender name and the store's contact email (where a test goes)
    return ok({ data: { shop: { name: 'E2E Store', contactEmail: `owner@${shopOf(url)}` } } })
  }
  if (query.includes('query StockAlertVariants')) {
    // The restock check and the product page's sign-up: the waiting variants as they are now
    const shop = shopOf(url)
    const ids = Array.isArray(variables.ids) ? variables.ids.map(String) : []
    return ok({ data: {
      shop: { name: 'E2E Store', contactEmail: `owner@${shop}`, primaryDomain: { url: `https://${shop}` } },
      nodes: ids.map((gid) => shopifyVariantNode(gid, shop)),
    } })
  }
  if (query.includes('query StoreWindowTitle')) {
    // The product a shopper's question is about, by the handle their browser named
    return ok({ data: { productByIdentifier: shopifyProducts.find((p) => p.handle === variables.handle) ?? null } })
  }
  if (query.includes('query StoreWindowText')) {
    // Names the shop, so a test can script the questions written for its own store
    const product = shopifyProducts.find((p) => p.id === variables.id)
    return ok({ data: { product: product ? { ...product, description: `${product.title}, sold by ${shopOf(url)}` } : null } })
  }
  if (query.includes('query StoreWindowSearch')) {
    // `title:word* status:active published_status:published`: a word of the title starting so
    const found = shopifyProducts.filter((p) => p.publishedAt && titleMatches(p.title, variables.search))
    return ok({ data: { products: { edges: found.map((node) => ({ node })) } } })
  }
  // `StoreWindowCollections(` and not `StoreWindowCollectionsById(`
  if (query.includes('query StoreWindowCollections(')) {
    return ok({ data: { collections: { nodes: shopifyCollections.filter((c) => titleMatches(c.title, variables.search)) } } })
  }
  if (query.includes('query StoreWindowCollectionsById')) {
    const ids = Array.isArray(variables.ids) ? variables.ids.map(String) : []
    return ok({ data: { nodes: ids.map((id) => shopifyCollections.find((c) => c.id === id) ?? null) } })
  }
  if (query.includes('query StoreWindowCurrency')) return ok({ data: { shop: { currencyCode: CURRENCY } } })
  if (query.includes('query StoreWindowCoupon')) return ok({ data: { codeDiscountNodeByCode: shopifyDiscountNode(variables.code) } })
  if (query.includes('query StoreWindowInCollections')) return ok({ data: { products: shopifyMembers(variables.search) } })
  if (query.includes('query StoreWindowMembers')) {
    return ok({ data: {
      ...(variables.anyNever ? { never: shopifyMembers(variables.never) } : {}),
      ...(variables.anyMore ? { more: shopifyMembers(variables.more) } : {}),
    } })
  }
  if (query.includes('query StoreWindowOrders')) {
    // What sold lately: the cap most, then the mug; a cancelled order for shirts doesn't count
    const order = (id: number, cancelledAt: string | null = null) =>
      ({ test: false, cancelledAt, lineItems: { nodes: [{ product: { id: `gid://shopify/Product/${id}` } }] } })
    return ok({ data: { orders: {
      nodes: [order(1), order(2), order(2), ...[1, 2, 3].map(() => order(3, '2026-01-01T00:00:00Z'))],
      pageInfo: { hasNextPage: false, endCursor: null },
    } } })
  }
  if (query.includes('query StoreWindowProducts')) {
    const ids = Array.isArray(variables.ids) ? variables.ids.map(String) : []
    return ok({ data: { nodes: ids.map((id) => shopifyProducts.find((p) => p.id === id) ?? null) } })
  }
  if (query.includes('query SearchProducts')) {
    return ok({ data: { products: { edges: shopifyProducts.map((node) => ({ cursor: node.id, node })), pageInfo: { hasNextPage: false, endCursor: null } } } })
  }
  if (query.includes('query GetOrder')) {
    const order = shopifyOrders.get(String(variables.id ?? '').split('/').at(-1) ?? '')
    return ok({ data: { order: order ? shopifyOrderNode(order) : null } })
  }
  return ok({ errors: [{ message: 'e2e fake has no answer for this query' }] })
}

/** How each provider says "bad request", so the backend's error handling sees the real shape. */
function providerRejection(provider: string, message: string): Answer {
  switch (provider) {
    case 'graph':
    case 'graph-instagram': return graphError(message)
    case 'telegram': return { status: 400, body: { ok: false, error_code: 400, description: `Bad Request: ${message}` } }
    case 'slack': return ok({ ok: false, error: 'msg_too_long', detail: message })
    case 'twilio': return { status: 400, body: { code: 21617, message, status: 400 } }
    default: return { status: 400, body: { message, error: message } }
  }
}

// ---------- faults ----------

function matchingFault(provider: string, action: string, haystack: string): Fault | undefined {
  for (const [id, fault] of faults) {
    if (fault.provider !== provider) continue
    if (fault.action && fault.action !== action) continue
    if (fault.contains && !haystack.includes(fault.contains)) continue
    if (fault.times !== undefined) {
      fault.times -= 1
      if (fault.times <= 0) faults.delete(id)
    }
    return fault
  }
  return undefined
}

// ---------- http ----------

async function route(req: IncomingMessage, res: ServerResponse) {
  const url = new URL(req.url ?? '/', 'http://fake-externals')
  const path = url.pathname

  if (path === '/health') return send(res, 200, { status: 'ok', calls: calls.length, faults: faults.size })
  if (path === '/__calls' && req.method === 'GET') {
    const q = url.searchParams
    const since = q.get('since')
    const contains = q.get('contains')
    return send(res, 200, calls.filter((c) =>
      (!q.get('provider') || c.provider === q.get('provider'))
      && (!q.get('action') || c.action === q.get('action'))
      && (!since || c.at >= since)
      && (!contains || `${c.path}\n${JSON.stringify(c.body)}`.includes(contains))))
  }
  if (path === '/__calls' && req.method === 'DELETE') {
    calls.length = 0
    return send(res, 200, { ok: true })
  }
  const faultPath = /^\/__faults\/([\w.-]+)$/.exec(path)
  if (faultPath && req.method === 'PUT') {
    const fault = parseBody(await readRaw(req), 'application/json') as Fault | null
    if (!fault?.provider || !fault.status) throw new HttpError(400, 'a fault needs provider and status')
    faults.set(faultPath[1], fault)
    return send(res, 200, { ok: true })
  }
  if (faultPath && req.method === 'DELETE') {
    faults.delete(faultPath[1])
    return send(res, 200, { ok: true })
  }
  // An order a test placed (cash on delivery, say): later reads and changes see it
  const placed = /^\/__shopify\/orders\/(\d+)$/.exec(path)
  if (placed && req.method === 'GET') {
    const order = shopifyOrders.get(placed[1])
    return order ? send(res, 200, order) : send(res, 404, { error: 'no such order' })
  }
  if (placed && req.method === 'PUT') {
    const order = parseBody(await readRaw(req), 'application/json') as Partial<ShopifyOrder> | null
    remember(shopifyOrders, placed[1], { email: '', number: placed[1], shipped: false, cancelledAt: null, refunded: 0,
      tags: [], ...(order ?? {}), id: placed[1] })
    return send(res, 200, shopifyOrders.get(placed[1]))
  }
  const restocked = /^\/__shopify\/back-on-sale\/([\w.-]+)$/.exec(path)
  if (restocked && req.method === 'PUT') {
    backOnSale.add(restocked[1])
    return send(res, 200, { ok: true })
  }

  const [, provider = '', ...rest] = path.split('/')
  const raw = await readRaw(req)
  const headers = Object.fromEntries(Object.entries(req.headers).map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : v ?? '']))
  const body = parseBody(raw, headers['content-type'] ?? '') as Record<string, unknown> | null
  const method = req.method ?? 'GET'
  counter += 1

  let action = rest.filter(Boolean).at(-1) ?? ''
  let token = ''
  if (provider === 'telegram') {
    // /telegram/bot<token>/<method>
    token = (rest[0] ?? '').replace(/^bot/, '')
    action = rest[1] ?? ''
  }

  // The query is in the haystack: Graph names the customer there (`me/conversations?user_id=`)
  const fault = matchingFault(provider, action, `${path}${url.search}\n${raw}`)
  const rejected = fault ? null : rejection(provider, action, method, body)
  let result: Answer
  if (fault) result = { status: fault.status, body: fault.body ?? {} }
  else if (rejected) result = providerRejection(provider, rejected)
  else if (provider === 'telegram') result = telegram(action, token, body)
  else result = await answer({ provider, origin: `http://${headers.host ?? '127.0.0.1'}`, action, method, url, headers, body })

  calls.push({
    at: new Date().toISOString(),
    provider, action, method, path,
    query: Object.fromEntries(url.searchParams),
    headers, body,
    status: result.status,
    response: result.body,
  })
  if (calls.length > MAX_CALLS) calls.splice(0, calls.length - MAX_CALLS)
  return send(res, result.status, result.body, result.headers)
}

const portArg = process.argv.indexOf('--port')
const port = Number(portArg > -1 ? process.argv[portArg + 1] : 14020)

createServer((req, res) => {
  route(req, res).catch((err: unknown) => {
    const status = err instanceof HttpError ? err.status : 500
    const message = err instanceof Error ? err.message : String(err)
    console.error(`[fake-externals] ${req.method} ${req.url} -> ${status}: ${message}`)
    send(res, status, { error: message })
  })
}).listen(port, '127.0.0.1', () => console.log(`[fake-externals] listening on http://127.0.0.1:${port}`))
