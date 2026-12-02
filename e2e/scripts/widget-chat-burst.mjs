#!/usr/bin/env node
// A burst of widget visitors who all send a chat message at once, while a probe
// times the dashboard API. Every visitor must get the AI's reply and the API
// must keep answering, without the pool ever running out: a chat message lets
// its connection go for the model call and then reads and writes from the event
// loop, the pattern that, in a burst of channel webhooks, used up the event
// loop's spare connections so the rest were refused.
//
// OSS edition, on a fresh database (it runs the first-run setup):
//
//   scripts/stack.sh reset && node scripts/widget-chat-burst.mjs [visitors=100]
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const require = createRequire(fileURLToPath(new URL('../../frontend/package.json', import.meta.url)))
const { io } = require('socket.io-client')

const BACKEND = 'http://127.0.0.1:18000'
const API = `${BACKEND}/api/v1`
const SITE = 'http://127.0.0.1:13000' // the customer page the widget is on
const FAKE_LLM = 'http://127.0.0.1:14010'
const VISITORS = Number(process.argv[2] || 100)
const SCENARIO = `chat-burst-${Date.now()}`
const REPLY = 'Your order is on its way.'
// About as long as a real model takes, so the burst's replies overlap
const MODEL_DELAY_MS = 1_500
const SOCKET_TIMEOUT_MS = 60_000
const REPLY_TIMEOUT_MS = 120_000
const PROBE_EVERY_MS = 100
// The API answering slower than this during the burst counts as a stall
const STALL_MS = 5_000
// stack.sh's backend log: the pool warns there when it overflows onto the event loop
const BACKEND_LOG = new URL('../.stack/backend.log', import.meta.url)
const POOL_FULL = 'Connection pool full'

async function call(method, path, { body, token, ip } = {}) {
  const headers = { 'content-type': 'application/json', origin: SITE }
  if (token) headers.authorization = `Bearer ${token}`
  if (ip) headers['x-forwarded-for'] = ip // one visitor per address, as nginx reports them
  const response = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined })
  const text = await response.text()
  if (!response.ok) throw new Error(`${method} ${path.replace(/[0-9a-f-]{36}/g, ':id')} → ${response.status}`)
  return text ? JSON.parse(text) : null
}

/** A fresh org whose widget's agent answers every message with REPLY, slowly. */
async function setUpWidget() {
  const scenario = await fetch(`${FAKE_LLM}/__scenarios/${SCENARIO}`, {
    method: 'PUT', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      rules: [{ reply: { message: REPLY, text: REPLY }, fault: { delayMs: MODEL_DELAY_MS } }] }),
  })
  if (!scenario.ok) throw new Error(`fake LLM scenario → ${scenario.status}`)
  const { access_token: admin } = await call('POST', '/organizations', { body: {
    name: 'Chat Burst Org', domain: 'chat-burst.example', timezone: 'UTC',
    admin_email: 'admin@chat-burst.example', admin_name: 'Burst Admin', admin_password: 'Burst-Passw0rd!x',
  } })
  await call('POST', '/ai/setup', { token: admin, body: {
    model_type: 'OPENAI_COMPATIBLE', model_name: 'e2e-fake', api_key: 'e2e-fake-key', base_url: `${FAKE_LLM}/v1`,
  } })
  const agent = await call('POST', '/agent', { token: admin, body: {
    name: 'Chat Burst Agent', agent_type: 'customer_support', instructions: [`Be brief. [[e2e:${SCENARIO}]]`],
  } })
  const widget = await call('POST', '/widgets', { token: admin, body: { name: 'Chat Burst Widget', agent_id: agent.id } })
  return { admin, widgetId: widget.id }
}

/** One visitor's token, as the page gets it. */
async function visitorToken(widgetId, ip) {
  const boot = await call('POST', `/widgets/${widgetId}/bootstrap`, { body: { host_origin: SITE }, ip })
  return (await call('GET', `/widgets/${widgetId}`, { token: boot.initialToken, ip })).token ?? boot.initialToken
}

/** Connects one visitor's socket; resolves with it once the conversation is open. */
function connect(token) {
  return new Promise((resolve, reject) => {
    // The framed widget connects from the frame's own origin: the API's here
    const socket = io(`${BACKEND}/widget`, {
      transports: ['websocket'], reconnection: false,
      auth: { conversation_token: token, page_url: `${SITE}/` }, extraHeaders: { origin: BACKEND },
    })
    const fail = problem => { clearTimeout(timer); socket.close(); reject(new Error(problem)) }
    const timer = setTimeout(() => fail('socket timed out'), SOCKET_TIMEOUT_MS)
    socket.on('connect', () => { clearTimeout(timer); resolve(socket) })
    socket.on('connect_error', error => fail(`socket refused: ${error?.data?.type || error?.message}`))
  })
}

/** Sends the message; resolves with what went wrong, or null once the AI's reply comes. */
function chat(socket, i) {
  return new Promise(resolve => {
    let done = false
    const finish = problem => {
      if (done) return
      done = true
      clearTimeout(timer)
      socket.close()
      resolve(problem)
    }
    const timer = setTimeout(() => finish('no reply'), REPLY_TIMEOUT_MS)
    socket.on('chat_response', reply => finish(reply?.message === REPLY ? null : `wrong reply: ${reply?.message}`))
    socket.on('error', error => finish(`socket error: ${error?.type || 'unknown'}`))
    socket.on('disconnect', () => finish('socket dropped'))
    socket.emit('chat', { message: `Where is my order? (visitor ${i})` })
  })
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
          fetch(`${API}/agent/list`, { headers: { authorization: `Bearer ${admin}` } }),
        ])
        if (answers.some(answer => !answer.ok)) probe.failures++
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

const { admin, widgetId } = await setUpWidget()
// Every visitor is in before anyone speaks, so the messages really land at once
const sockets = await Promise.all(Array.from({ length: VISITORS }, async (_, i) => {
  try {
    return await connect(await visitorToken(widgetId, `10.8.${Math.floor(i / 250)}.${(i % 250) + 1}`))
  } catch (error) {
    return error.message
  }
}))
const warningsBefore = poolFullWarnings()
const probe = startProbe(admin)
const started = Date.now()
const problems = (await Promise.all(sockets.map((socket, i) => typeof socket === 'string' ? socket : chat(socket, i))))
  .filter(Boolean)
const seconds = (Date.now() - started) / 1000
probe.running = false
await probe.done
const poolFull = poolFullWarnings() - warningsBefore

const counts = problems.reduce((all, problem) => ({ ...all, [problem]: (all[problem] ?? 0) + 1 }), {})
console.log(`${VISITORS - problems.length}/${VISITORS} visitors answered in ${seconds.toFixed(1)}s; ` +
  `API worst ${probe.worstMs}ms, ${probe.failures} probe failures, ${poolFull} "${POOL_FULL}" warnings`)
for (const [problem, count] of Object.entries(counts)) console.log(`  ${count} × ${problem}`)
process.exit(problems.length || probe.failures || probe.worstMs > STALL_MS || poolFull ? 1 : 0)
