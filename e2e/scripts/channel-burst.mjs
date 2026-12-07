#!/usr/bin/env node
// A burst of WhatsApp webhooks, all at once: messages from different customers
// plus the delivery receipts that come with busy sending, while a probe times
// the dashboard API. Every customer must get the AI's reply and the API must
// keep answering, without the pool ever running out: channel background
// tasks once took their database connection on the event loop, so a full pool
// refused them (the customer never heard back), or held the request slots
// through slow calls (the dashboard stalled behind the webhooks).
//
// OSS edition, on a fresh database (it runs the first-run setup):
//
//   scripts/stack.sh reset && node scripts/channel-burst.mjs [messages=100]
import { createHmac, randomInt } from 'node:crypto'
import { readFileSync } from 'node:fs'

const BACKEND = 'http://127.0.0.1:18000'
const API = `${BACKEND}/api/v1`
const FAKE_LLM = 'http://127.0.0.1:14010/v1'
const FAKE_EXTERNALS = 'http://127.0.0.1:14020'
const META_APP_SECRET = 'e2e-meta-app-secret' // META_APP_SECRET in .env.e2e
const MESSAGES = Number(process.argv[2] || 100)
const RECEIPTS_PER_MESSAGE = 2
const REPLY_TIMEOUT_MS = 120_000
const PROBE_EVERY_MS = 100
// The API answering slower than this during the burst counts as a stall
const STALL_MS = 5_000
// stack.sh's backend log: the pool warns there when it overflows onto the event loop
const BACKEND_LOG = new URL('../.stack/backend.log', import.meta.url)
const POOL_FULL = 'Connection pool full'

function digits(n) {
  let out = String(randomInt(1, 10))
  while (out.length < n) out += String(randomInt(0, 10))
  return out
}

async function call(method, path, { body, token } = {}) {
  const headers = { 'content-type': 'application/json' }
  if (token) headers.authorization = `Bearer ${token}`
  const response = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined })
  const text = await response.text()
  if (!response.ok) throw new Error(`${method} ${path.replace(/[0-9a-f-]{36}/g, ':id')} → ${response.status}`)
  return text ? JSON.parse(text) : null
}

/** A fresh org whose WhatsApp number answers with the fake LLM. */
async function setUpNumber() {
  const { access_token: admin } = await call('POST', '/organizations', { body: {
    name: 'Channel Burst Org', domain: 'channel-burst.example', timezone: 'UTC',
    admin_email: 'admin@channel-burst.example', admin_name: 'Burst Admin', admin_password: 'Burst-Passw0rd!x',
  } })
  await call('POST', '/ai/setup', { token: admin, body: {
    model_type: 'OPENAI_COMPATIBLE', model_name: 'e2e-fake', api_key: 'e2e-fake-key', base_url: FAKE_LLM,
  } })
  const agent = await call('POST', '/agent', { token: admin, body: {
    name: 'Burst Agent', agent_type: 'customer_support', instructions: ['Be brief.'],
  } })
  const phoneNumberId = digits(15)
  // The fake Graph lets a token that names a node act for it (see fake-externals)
  const account = await call('POST', '/channels/meta/whatsapp', { token: admin, body: {
    phone_number_id: phoneNumberId, access_token: `owns:${phoneNumberId}:burst`,
  } })
  await call('POST', `/channels/agent-config/${account.id}`, { token: admin, body: { agent_id: agent.id, is_active: true } })
  return { admin, phoneNumberId }
}

/** One Meta webhook POST, signed as Meta signs it; resolves with what went wrong, or null. */
async function deliver(value) {
  const json = JSON.stringify({ object: 'whatsapp_business_account',
    entry: [{ id: digits(15), changes: [{ field: 'messages', value: { messaging_product: 'whatsapp', ...value } }] }] })
  const signature = `sha256=${createHmac('sha256', META_APP_SECRET).update(json).digest('hex')}`
  try {
    const response = await fetch(`${API}/webhooks/meta`, {
      method: 'POST', body: json, headers: { 'content-type': 'application/json', 'x-hub-signature-256': signature },
    })
    return response.ok ? null : `webhook refused: ${response.status}`
  } catch (error) {
    return `webhook failed: ${error.message}`
  }
}

function message(phoneNumberId, waId, i) {
  return deliver({ metadata: { phone_number_id: phoneNumberId },
    contacts: [{ wa_id: waId, profile: { name: `Burst Customer ${i}` } }],
    messages: [{ from: waId, id: `wamid.burst-in-${waId}`, timestamp: String(Math.floor(Date.now() / 1000)),
      type: 'text', text: { body: 'Where is my order?' } }] })
}

function receipt(phoneNumberId, status) {
  return deliver({ metadata: { phone_number_id: phoneNumberId },
    statuses: [{ id: `wamid.burst-out-${digits(12)}`, status, timestamp: String(Math.floor(Date.now() / 1000)), recipient_id: digits(12) }] })
}

/** The customers the number has sent a reply to so far (text, or buttons). */
async function answered(phoneNumberId, waIds) {
  const params = new URLSearchParams({ provider: 'graph', action: 'messages', contains: phoneNumberId })
  const calls = await (await fetch(`${FAKE_EXTERNALS}/__calls?${params}`)).json()
  const replied = new Set(calls
    .filter(c => c.status === 200 && c.path.includes(`/${phoneNumberId}/messages`)
      && (c.body?.type === 'text' || c.body?.type === 'interactive'))
    .map(c => String(c.body.to).replace(/^\+/, '')))
  return waIds.filter(waId => replied.has(waId))
}

/** Times /health and an authenticated dashboard read every PROBE_EVERY_MS until stopped. */
function startProbe(admin) {
  const probe = { worstMs: 0, failures: 0, running: true }
  probe.done = (async () => {
    while (probe.running) {
      const started = Date.now()
      try {
        const answers = await Promise.all([
          fetch(`${BACKEND}/health`),
          fetch(`${API}/channels/accounts`, { headers: { authorization: `Bearer ${admin}` } }),
        ])
        if (answers.some(answer => answer.status >= 500)) probe.failures++
        await Promise.all(answers.map(answer => answer.text()))
      } catch {
        probe.failures++
      }
      probe.worstMs = Math.max(probe.worstMs, Date.now() - started)
      await new Promise(resolve => setTimeout(resolve, PROBE_EVERY_MS))
    }
  })()
  return probe
}

/** How often the pool has warned it was full, so far. */
function poolFullWarnings() {
  try {
    return readFileSync(BACKEND_LOG, 'utf8').split(POOL_FULL).length - 1
  } catch {
    return 0 // not run under stack.sh: the probe and the replies still decide
  }
}

const { admin, phoneNumberId } = await setUpNumber()
const warningsBefore = poolFullWarnings()
const waIds = Array.from({ length: MESSAGES }, () => digits(12))
const probe = startProbe(admin)
const started = Date.now()

const deliveries = await Promise.all([
  ...waIds.map((waId, i) => message(phoneNumberId, waId, i)),
  ...Array.from({ length: MESSAGES * RECEIPTS_PER_MESSAGE }, (_, i) => receipt(phoneNumberId, i % 2 ? 'read' : 'delivered')),
])
let replied = []
while (Date.now() - started < REPLY_TIMEOUT_MS) {
  replied = await answered(phoneNumberId, waIds)
  if (replied.length === waIds.length) break
  await new Promise(resolve => setTimeout(resolve, 500))
}
const seconds = (Date.now() - started) / 1000
probe.running = false
await probe.done
const poolFull = poolFullWarnings() - warningsBefore

const problems = deliveries.filter(Boolean)
const counts = problems.reduce((all, problem) => ({ ...all, [problem]: (all[problem] ?? 0) + 1 }), {})
console.log(`${replied.length}/${MESSAGES} customers answered in ${seconds.toFixed(1)}s ` +
  `(${MESSAGES * RECEIPTS_PER_MESSAGE} receipts alongside); API worst ${probe.worstMs}ms, ${probe.failures} probe failures, ` +
  `${poolFull} "${POOL_FULL}" warnings`)
for (const [problem, count] of Object.entries(counts)) console.log(`  ${count} × ${problem}`)
const unanswered = replied.length < MESSAGES
process.exit(unanswered || problems.length || probe.failures || probe.worstMs > STALL_MS || poolFull ? 1 : 0)
