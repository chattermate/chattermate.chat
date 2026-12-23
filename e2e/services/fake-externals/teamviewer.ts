// TeamViewer's Web API (https://webapi.teamviewer.com/api/v1/docs), as far as
// remote support sessions go. Every script token belongs to a working account,
// except one naming what is wrong with it:
//   …refused…     TeamViewer doesn't know the token (deleted, mistyped)
//   …no-sessions… the token may not read or create sessions

import { createHash } from 'node:crypto'
import type { Answer, Call } from './server.ts'

const SESSION_LIFETIME_MS = 24 * 60 * 60 * 1000

let created = 0
const codes = new Set<string>()

// What TeamViewer documents for a new session, and for a change to one. It
// refuses anything else, so a misspelled field fails here too
const NEW_SESSION_FIELDS = ['groupid', 'groupname', 'valid_until', 'waiting_message', 'description', 'end_customer',
  'assigned_userid', 'custom_api', 'support_session_type']
const CHANGE_FIELDS = [...NEW_SESSION_FIELDS.filter((field) => !['valid_until', 'support_session_type'].includes(field)), 'state']
const CUSTOMER_NAME_MAX_CHARS = 100

const refusal = (status: number, error: string, description: string): Answer =>
  ({ status, body: { error, error_description: description, error_code: status === 401 ? 2 : 0 } })

/** Why TeamViewer would refuse this body, or null. */
function problemWith(body: Record<string, unknown> | null, fields: string[]): string | null {
  const unknown = Object.keys(body ?? {}).find((field) => !fields.includes(field))
  if (unknown) return `'${unknown}' is not a parameter.`
  const customer = body?.end_customer as { name?: string } | undefined
  if ((customer?.name?.length ?? 0) > CUSTOMER_NAME_MAX_CHARS) return "'end_customer.name' is too long."
  if (body?.state !== undefined && !['open', 'closed'].includes(String(body.state))) return "'state' must be open or closed."
  return null
}

/** A new session's code, in TeamViewer's shape (s12-345-678). */
function newCode(): string {
  created += 1
  const digits = parseInt(createHash('sha256').update(`${process.pid}:${created}`).digest('hex').slice(0, 10), 16)
  const code = String(digits % 1e8).padStart(8, '0').replace(/^(..)(...)(...)$/, 's$1-$2-$3')
  return codes.has(code) ? newCode() : code
}

function createSession(body: Record<string, unknown> | null): Answer {
  if (!body?.groupid && !body?.groupname) return refusal(400, 'invalid_request', "'groupid' or 'groupname' is required.")
  const problem = problemWith(body, NEW_SESSION_FIELDS)
  if (problem) return refusal(400, 'invalid_request', problem)
  const code = newCode()
  codes.add(code)
  return { status: 200, body: {
    code,
    state: 'open',
    end_customer_link: `https://get.teamviewer.com/${code}`,
    supporter_link: `https://get.teamviewer.com/v15/${code}/supporter`,
    webclient_supporter_link: `https://web.teamviewer.com/session/${code}`,
    valid_until: new Date(Date.now() + SESSION_LIFETIME_MS).toISOString(),
    end_customer: body.end_customer ?? null,
  } }
}

export function teamviewer({ action, method, headers, body }: Call): Answer {
  const token = (headers.authorization ?? '').replace(/^Bearer\s+/i, '')
  const known = token !== '' && !token.includes('refused')
  // ping answers 200 for any token, and says there whether it is one
  if (action === 'ping') return { status: 200, body: { token_valid: known } }
  if (!known) return refusal(401, 'invalid_token', 'Access token invalid.')
  if (action === 'account') return { status: 200, body: { userid: 'u1', name: 'Robin Support', company_name: 'E2E Remote Ltd' } }
  if (token.includes('no-sessions')) return refusal(403, 'access_denied', 'The token has no access to sessions.')
  if (action === 'sessions') {
    return method === 'POST' ? createSession(body) : { status: 200, body: { sessions: [] } }
  }
  // PUT /api/v1/sessions/<code>, e.g. to close it: tests read that off the recorded calls
  if (method !== 'PUT' || !codes.has(action)) return refusal(404, 'not_found', 'The session does not exist.')
  const problem = problemWith(body, CHANGE_FIELDS)
  return problem ? refusal(400, 'invalid_request', problem) : { status: 204, body: null }
}
