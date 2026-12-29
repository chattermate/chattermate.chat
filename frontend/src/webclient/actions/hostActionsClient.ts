/*
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

/**
 * The widget frame's side of in-app actions.
 *
 * The page registers code for its actions through the embed loader
 * (ChatterMate.registerActions). This client tells the server which ones the
 * page has, takes each action_request the server sends, asks the visitor first
 * when the action's policy says so, has the page run it, and reports the outcome
 * as action_result. The server decides what may run; the confirm card is drawn
 * here, by the widget, so the model can never skip it.
 *
 * Some actions run on the server (runs_on: 'server', such as a store refund):
 * the widget only asks. A yes is sent as 'approved', the server runs it and
 * reports the outcome as action_outcome; the page is never involved.
 *
 * Every call the server sends gets an answer: a card nobody answers in time is
 * reported as 'unanswered', and a page that never previews a call is asked about
 * it anyway. A call left without one would hold the reply until the server gave up.
 */

export type ConfirmPolicy = 'never' | 'always' | 'when_overwriting'
export type ActionStatus = 'ok' | 'error' | 'declined' | 'timeout' | 'unanswered'

export interface ActionRequest {
  call_id: string
  name: string
  label: string
  args: Record<string, unknown>
  confirm: ConfirmPolicy
  timeout_s: number
  /** How long the card waits for the visitor before the widget gives up. */
  confirm_timeout_s?: number
  /** Who runs it once approved: the page (the default) or the server. */
  runs_on?: 'page' | 'server'
  /** A server-run action's own account of what will happen. */
  details?: unknown
  /** A server-run action's wording for the "no" button. */
  decline_label?: string
  /** The business's own text for the card (Markdown links), from the action's
   *  declaration on the server; never from the model. */
  confirm_text?: string | null
}

/** The server's report on an action it ran after the visitor approved it. */
export interface ServerOutcome {
  call_id: string
  status: string
  summary?: string | null
  error?: string | null
}

export interface ActionPreview {
  before: unknown
  after: unknown
}

/** What the visitor is asked to approve. */
export interface PendingConfirm {
  request: ActionRequest
  /** Set for "asks if overwriting": what changes. */
  preview: ActionPreview | null
  /** For "always asks": the page's own account of what will happen
   *  ("To: billing@acme.example"), shown instead of the raw arguments. */
  details: ActionDetail[] | null
}

export interface ActionDetail {
  key: string
  value: string
}

/** Most detail lines a page can put on a card, and the longest value. */
export const DETAILS_MAX = 8
export const DETAIL_MAX_CHARS = 200
/** Longest confirm text the card draws (the server caps it when saved). */
export const CONFIRM_TEXT_MAX_CHARS = 500

/** A server-run action's detail lines ([{key, value}]): strings only, within the same limits. */
export function serverDetailsOf(details: unknown): ActionDetail[] | null {
  if (!Array.isArray(details)) return null
  const lines = details
    .filter((d): d is ActionDetail => !!d && typeof d.key === 'string' && typeof d.value === 'string'
      && !!d.key.trim() && !!d.value.trim())
    .slice(0, DETAILS_MAX)
    .map((d) => ({ key: d.key.trim().slice(0, 60), value: d.value.trim().slice(0, DETAIL_MAX_CHARS) }))
  return lines.length ? lines : null
}

/** The `details` a page's preview gave for an always-ask action: scalar values only. */
export function detailsOf(preview: unknown): ActionDetail[] | null {
  const details = preview && typeof preview === 'object' ? (preview as Record<string, unknown>).details : null
  if (!details || typeof details !== 'object' || Array.isArray(details)) return null
  const lines = Object.entries(details as Record<string, unknown>)
    .filter(([key, value]) => key.trim() && ['string', 'number', 'boolean'].includes(typeof value) && String(value).trim())
    .slice(0, DETAILS_MAX)
    .map(([key, value]) => ({ key: key.trim().slice(0, 60), value: String(value).trim().slice(0, DETAIL_MAX_CHARS) }))
  return lines.length ? lines : null
}

/** How an action ended, for the line the chat shows about it. */
export interface ActionOutcome {
  label: string
  status: ActionStatus
  /** What changed, when the page previewed it (asks-if-overwriting actions). */
  preview: ActionPreview | null
  /** The page's own one-line account of what it did: `summary` in its result. */
  summary: string | null
  error: string | null
}

/** Longest summary a page's result can put in the chat. */
export const SUMMARY_MAX_CHARS = 140

function summaryOf(result: unknown): string | null {
  const summary = result && typeof result === 'object' ? (result as Record<string, unknown>).summary : null
  return typeof summary === 'string' && summary.trim() ? summary.trim().slice(0, SUMMARY_MAX_CHARS) : null
}

/** A reply chip: sends its text, or runs one of the page's actions. */
export interface PageChip {
  label: string
  kind: 'text' | 'action'
  value: string
  /** For action chips: how the widget asks and how long the page gets. */
  action?: { label: string; confirm: ConfirmPolicy; timeout_s: number }
}

/** A message shown in the chat on the page's behalf: its prompt(), or a journey step. */
export interface HostPrompt {
  message: string
  chips: PageChip[]
  open: boolean
  source: 'host' | 'journey'
}

/** Longest prompt the widget shows, and how many reply chips it offers. */
export const PROMPT_MAX_CHARS = 2000
export const PROMPT_MAX_SUGGESTIONS = 4

export function toHostPrompt(data: Record<string, unknown>): HostPrompt | null {
  if (typeof data.message !== 'string' || !data.message.trim()) return null
  const chips: PageChip[] = Array.isArray(data.suggestions)
    ? data.suggestions.filter((s): s is string => typeof s === 'string' && !!s.trim())
        .map((s) => ({ label: s.slice(0, 80), kind: 'text' as const, value: s.slice(0, 500) }))
        .slice(0, PROMPT_MAX_SUGGESTIONS)
    : []
  return { message: data.message.slice(0, PROMPT_MAX_CHARS), chips, open: data.open === true, source: 'host' }
}

export interface HostActionsDeps {
  /** Post a message to the embedding page. */
  postToHost: (message: Record<string, unknown>) => void
  /** Send a socket event to the server. */
  emit: (event: string, data: unknown) => void
  /** Origin of the embedding page, or null when it can't be trusted. */
  trustedHostOrigin: () => string | null
  /** Called whenever the card to show changes (null hides it). */
  onConfirmChange: (pending: PendingConfirm | null) => void
  /** The page asked the widget to show a message. */
  onPrompt?: (prompt: HostPrompt) => void
  /** An action finished, however it ended. */
  onOutcome?: (outcome: ActionOutcome) => void
  setTimer?: (fn: () => void, ms: number) => unknown
  clearTimer?: (handle: unknown) => void
}

/** Extra time past an action's own timeout before the widget gives up on the page. */
export const PAGE_GRACE_MS = 2000
/** How long a card waits for the visitor when the server didn't say (a chip's card). */
export const CONFIRM_TIMEOUT_DEFAULT_S = 300
/** How many answered calls the widget remembers, so a late replay of one gets its answer again. */
export const SETTLED_REMEMBERED = 50

export function createHostActionsClient(deps: HostActionsDeps) {
  const setTimer = deps.setTimer ?? ((fn, ms) => setTimeout(fn, ms))
  const clearTimer = deps.clearTimer ?? ((handle) => clearTimeout(handle as ReturnType<typeof setTimeout>))

  let names: string[] = []
  let context: Record<string, unknown> | null = null
  let pending: PendingConfirm | null = null
  // Calls the page is running: their give-up timer, whether the visitor approved
  // them, and what the chat says about them once they end.
  interface Running { timer: unknown; confirmed: boolean | null; label: string; preview: ActionPreview | null }
  const waiting = new Map<string, Running>()
  // Calls the widget itself started (a journey's action chip): told to a callback, not the server.
  const local = new Map<string, (status: ActionStatus) => void>()
  const previews = new Map<string, ActionRequest>()
  // Give-up timers: one for the card on screen, one per call the page is previewing.
  let cardTimer: unknown = null
  const previewTimers = new Map<string, unknown>()
  // Server-run calls the visitor approved, waiting on the server's outcome: their label.
  const onServer = new Map<string, string>()
  // Calls this widget has answered, with the answer: the server may replay one
  // before it has recorded the answer, and gets the same answer again.
  const settled = new Map<string, Record<string, unknown>>()

  // The last card a message was written past, until the server sends another call.
  let passedOver: string | null = null

  function remember(result: Record<string, unknown> & { call_id: string }) {
    settled.set(result.call_id, result)
    if (settled.size > SETTLED_REMEMBERED) settled.delete(settled.keys().next().value as string)
  }

  function answer(result: Record<string, unknown> & { call_id: string }) {
    remember(result)
    deps.emit('action_result', result)
  }

  /** Tell the server what this page offers. Sent again on every connection. */
  function announce() {
    const hostOrigin = deps.trustedHostOrigin()
    if (hostOrigin && names.length) deps.emit('actions_available', { names, host_origin: hostOrigin })
    if (context) deps.emit('set_context', { context })
  }

  function setNames(value: unknown) {
    names = Array.isArray(value) ? value.filter((n): n is string => typeof n === 'string') : []
    announce()
  }

  function setContext(value: unknown) {
    context = value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null
    if (context) deps.emit('set_context', { context })
  }

  function tell(label: string, status: ActionStatus, preview: ActionPreview | null, extra: Record<string, unknown> = {}) {
    deps.onOutcome?.({
      label,
      status,
      preview,
      summary: status === 'ok' ? summaryOf(extra.result) : null,
      error: typeof extra.error === 'string' && extra.error ? extra.error : null,
    })
  }

  function report(callId: string, status: ActionStatus, extra: Record<string, unknown> = {}) {
    const running = waiting.get(callId)
    if (running) {
      clearTimer(running.timer)
      tell(running.label, status, running.preview, extra)
    }
    waiting.delete(callId)
    const done = local.get(callId)
    if (done) {
      local.delete(callId)
      done(status)
      return
    }
    const confirmed = running?.confirmed ?? undefined
    answer({ call_id: callId, status, confirmed, ...extra })
  }

  function setPending(next: PendingConfirm | null) {
    // A chip's card gives way to the agent's: the server is waiting on its
    // answer, and the chip's run ends as declined rather than hanging.
    const replaced = pending && next ? local.get(pending.request.call_id) : undefined
    if (replaced && pending) {
      local.delete(pending.request.call_id)
      replaced('declined')
    }
    if (cardTimer !== null) clearTimer(cardTimer)
    cardTimer = next ? startCardTimer(next.request) : null
    pending = next
    deps.onConfirmChange(next)
  }

  function startCardTimer(request: ActionRequest) {
    const seconds = request.confirm_timeout_s ?? CONFIRM_TIMEOUT_DEFAULT_S
    return setTimer(() => {
      if (pending?.request.call_id === request.call_id) giveUpOnCard()
    }, Math.max(1, seconds) * 1000)
  }

  /** Nobody answered the card in time: it did not run, and the reply is told so. */
  function giveUpOnCard() {
    if (!pending) return
    const { request, preview } = pending
    cardTimer = null
    pending = null
    deps.onConfirmChange(null)
    forgetPreview(request.call_id)
    tell(request.label, 'unanswered', preview)
    const done = local.get(request.call_id)
    if (done) {
      local.delete(request.call_id)
      done('unanswered')
      return
    }
    answer({ call_id: request.call_id, status: 'unanswered' })
  }

  /** Ask the page what a call would change, and ask the visitor anyway if it never says. */
  function requestPreview(request: ActionRequest) {
    previews.set(request.call_id, request)
    previewTimers.set(request.call_id, setTimer(() => {
      if (!previews.has(request.call_id)) return
      forgetPreview(request.call_id)
      // An always-ask card is already up; any other is shown now, with its arguments
      if (request.confirm !== 'always') setPending({ request, preview: null, details: null })
    }, Math.max(1, request.timeout_s) * 1000 + PAGE_GRACE_MS))
    deps.postToHost({ type: 'ACTION_PREVIEW', callId: request.call_id, name: request.name, args: request.args })
  }

  function forgetPreview(callId: string) {
    previews.delete(callId)
    const timer = previewTimers.get(callId)
    if (timer !== undefined) clearTimer(timer)
    previewTimers.delete(callId)
  }

  function runOnPage(request: ActionRequest, confirmed: boolean | null, preview: ActionPreview | null = null) {
    const ms = Math.max(1, request.timeout_s) * 1000 + PAGE_GRACE_MS
    waiting.set(request.call_id, {
      timer: setTimer(() => report(request.call_id, 'timeout'), ms),
      confirmed,
      label: request.label,
      preview,
    })
    deps.postToHost({
      type: 'ACTION_RUN',
      callId: request.call_id,
      name: request.name,
      args: request.args,
      timeoutS: request.timeout_s,
    })
  }

  /** A replay of a call still asking: its confirm text may now be filled from
   *  page context that arrived after the first send (a reconnect). */
  function refreshConfirmText(request: ActionRequest) {
    const previewing = previews.get(request.call_id)
    if (previewing) previews.set(request.call_id, { ...previewing, confirm_text: request.confirm_text })
    if (pending?.request.call_id === request.call_id && pending.request.confirm_text !== request.confirm_text) {
      pending = { ...pending, request: { ...pending.request, confirm_text: request.confirm_text } }
      deps.onConfirmChange(pending)
    }
  }

  /** The server asks the page to run an action. */
  function handleRequest(request: ActionRequest) {
    if (!request || typeof request.call_id !== 'string') return
    const answered = settled.get(request.call_id)
    if (answered) {
      deps.emit('action_result', answered)
      return
    }
    passedOver = null
    // A replay (after a reconnect) of a call already running, previewing or on screen.
    if (waiting.has(request.call_id) || previews.has(request.call_id) || onServer.has(request.call_id)
      || pending?.request.call_id === request.call_id) {
      refreshConfirmText(request)
      return
    }
    if (request.runs_on === 'server') {
      // Always asked, and only asked: the page has no part in it.
      setPending({ request, preview: null, details: serverDetailsOf(request.details) })
      return
    }
    if (request.confirm === 'always') {
      // The card shows at once; the page may then say what the call will do,
      // which matters most for a chip, whose call carries no arguments.
      setPending({ request, preview: null, details: null })
      requestPreview(request)
      return
    }
    if (request.confirm === 'when_overwriting') {
      requestPreview(request)
      return
    }
    runOnPage(request, null)
  }

  /** A message from the embedding page (via the loader). Returns true if it was ours. */
  function handleHostMessage(data: Record<string, unknown>): boolean {
    switch (data.type) {
      case 'HOST_ACTIONS':
        setNames(data.names)
        return true
      case 'HOST_CONTEXT':
        setContext(data.context)
        return true
      case 'HOST_PROMPT': {
        const prompt = toHostPrompt(data)
        if (prompt) deps.onPrompt?.(prompt)
        return true
      }
      case 'ACTION_PREVIEW_DONE': {
        const request = previews.get(String(data.callId))
        if (!request) return true
        forgetPreview(request.call_id)
        if (request.confirm === 'always') {
          // Only onto the card still asking about this call; it may be answered already.
          const details = detailsOf(data.preview)
          if (details && pending?.request.call_id === request.call_id) {
            pending = { ...pending, details }
            deps.onConfirmChange(pending)
          }
          return true
        }
        const preview = data.preview as ActionPreview | null
        if (preview && typeof preview === 'object') setPending({ request, preview, details: null })
        else runOnPage(request, null)
        return true
      }
      case 'ACTION_DONE': {
        const callId = String(data.callId)
        if (!waiting.has(callId)) return true
        const status = (['ok', 'error', 'timeout'] as const).includes(data.status as 'ok')
          ? (data.status as ActionStatus)
          : 'error'
        report(callId, status, {
          result: status === 'ok' ? data.result : undefined,
          error: typeof data.error === 'string' ? data.error : undefined,
        })
        return true
      }
      default:
        return false
    }
  }

  /** The visitor approved the card. */
  function approve() {
    if (!pending) return
    const { request, preview } = pending
    setPending(null)
    forgetPreview(request.call_id)
    if (request.runs_on === 'server') {
      onServer.set(request.call_id, request.label)
      deps.emit('action_result', { call_id: request.call_id, status: 'approved', confirmed: true })
      return
    }
    // The server hears the yes before the result: a call that then gets no
    // answer is one the page may have run, not a card nobody answered. Its own
    // event, so it never uses up the chat allowance the result needs.
    if (!local.has(request.call_id)) deps.emit('action_approved', { call_id: request.call_id })
    runOnPage(request, true, preview)
  }

  /** The server ran an action the visitor approved: show how it went. */
  function handleServerOutcome(outcome: ServerOutcome) {
    const label = outcome && onServer.get(outcome.call_id)
    if (!label) return
    onServer.delete(outcome.call_id)
    const status: ActionStatus = outcome.status === 'ok' ? 'ok' : 'error'
    tell(label, status, null, {
      result: { summary: outcome.summary ?? undefined },
      error: outcome.error ?? undefined,
    })
  }

  /** The visitor said no: the action does not run. */
  function decline() {
    if (!pending) return
    const { request, preview } = pending
    setPending(null)
    forgetPreview(request.call_id)
    tell(request.label, 'declined', preview)
    const done = local.get(request.call_id)
    if (done) {
      local.delete(request.call_id)
      done('declined')
      return
    }
    answer({ call_id: request.call_id, status: 'declined', confirmed: false })
  }

  /**
   * The visitor wrote a message instead of answering the card: what it asked
   * about does not run, and the card goes. Returns the server's call id, sent
   * with the message so the server closes that call and answers the message
   * rather than holding it behind the card; null when no server call was asking.
   * Later messages name it again, in case the server refused the first one (its
   * file, say) before closing the call; it ignores a call already closed.
   */
  function passOver(): string | null {
    if (!pending) return passedOver
    const { request, preview } = pending
    setPending(null)
    forgetPreview(request.call_id)
    tell(request.label, 'unanswered', preview)
    const done = local.get(request.call_id)
    if (done) {
      local.delete(request.call_id)
      done('unanswered')
      return passedOver
    }
    // A replay before the server has the message gets this answer, not a new card
    remember({ call_id: request.call_id, status: 'unanswered' })
    passedOver = request.call_id
    return passedOver
  }

  /** Run an action the widget itself started (a chip), with the same asking
   *  first. False when it can't start now: another call is running or asking. */
  function runLocal(chip: PageChip, onDone: (status: ActionStatus) => void): boolean {
    if (chip.kind !== 'action' || !chip.action) return false
    if (pending || local.size > 0 || waiting.size > 0 || previews.size > 0) return false
    const callId = `chip-${chip.value}-${Date.now()}`
    local.set(callId, onDone)
    handleRequest({
      call_id: callId,
      name: chip.value,
      label: chip.action.label,
      args: {},
      confirm: chip.action.confirm,
      timeout_s: chip.action.timeout_s,
    })
    return true
  }

  function dispose() {
    for (const running of waiting.values()) clearTimer(running.timer)
    waiting.clear()
    for (const timer of previewTimers.values()) clearTimer(timer)
    previewTimers.clear()
    previews.clear()
    local.clear()
    onServer.clear()
    setPending(null)
  }

  return { announce, handleRequest, handleHostMessage, handleServerOutcome, approve, decline, passOver, runLocal, dispose }
}

export type HostActionsClient = ReturnType<typeof createHostActionsClient>
