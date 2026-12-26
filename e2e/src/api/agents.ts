import type { ApiClient } from './client'
import { sql, uuid } from '../support/db'

export interface Agent {
  id: string
  name: string
}

export interface NewAgent {
  name: string
  instructions: string[]
  agentType?: 'customer_support' | 'sales' | 'tech_support' | 'general' | 'custom'
  transferToHuman?: boolean
  /** The teams its chats are handed to; without one they wait for everyone who can answer them. */
  groupIds?: string[]
  /** The widget asks for a star rating when the agent ends the chat. */
  askForRating?: boolean
  /** The widget only loads with a conversation token from /generate-token. */
  requireTokenAuth?: boolean
  /** Offer the AI's quick replies as tappable buttons (website chat and messaging channels). */
  channelQuickReplies?: boolean
  /** Visitors may attach files (once a person has joined the chat). */
  allowAttachments?: boolean
}

export async function createAgent(api: ApiClient, agent: NewAgent): Promise<Agent> {
  const created = await api.post<Agent>('/agent', {
    data: {
      name: agent.name,
      agent_type: agent.agentType ?? 'customer_support',
      instructions: agent.instructions,
      transfer_to_human: agent.transferToHuman ?? false,
      ask_for_rating: agent.askForRating ?? false,
      require_token_auth: agent.requireTokenAuth ?? false,
      channel_quick_replies: agent.channelQuickReplies ?? false,
      allow_attachments: agent.allowAttachments ?? false,
    },
  })
  if (agent.groupIds?.length) {
    await api.put(`/agent/${created.id}/groups`, { data: agent.groupIds })
  }
  return { id: String(created.id), name: created.name }
}

/**
 * As an agent that chose the original widget before it was removed: its stored
 * customization still says widget_ui version 1. No API stores that any more.
 */
export function storeOriginalDesignChoice(agentId: string): void {
  sql(`UPDATE agent_customizations
       SET customization_metadata = (COALESCE(customization_metadata::jsonb, '{}'::jsonb) || '{"widget_ui": {"version": 1}}'::jsonb)::json
       WHERE agent_id = '${uuid(agentId)}'`)
}

/** Turns lead capture on without the consent gate, so a scripted reply records the lead. */
/** A detail a lead-capture agent collects, as the Lead Capture tab saves it. */
export interface LeadField {
  key: string
  label?: string
  standard?: boolean
  required?: boolean
  /** Fixed answers; a value that is none of them isn't saved. */
  options?: string[]
}

/** Lead capture on, without the consent gate; `fields` replaces the default set. */
export async function enableLeadCapture(api: ApiClient, agentId: string, fields?: LeadField[]): Promise<void> {
  await api.put(`/agent/${agentId}/lead-capture`, { data: { enabled: true, require_consent: false, ...(fields && { fields }) } })
}

/** The org's agents as the agent list reads them. */
export async function listAgents(api: ApiClient): Promise<Array<Agent & { display_name: string | null, instructions: string[] }>> {
  return api.get('/agent/list')
}

/** The agent's rate limiting, as its settings save it: chat messages allowed per visitor address. */
export async function limitMessages(api: ApiClient, agentId: string, limits: { perDay: number; perSecond: number }): Promise<void> {
  await api.put(`/agent/${agentId}`, {
    data: { enable_rate_limiting: true, overall_limit_per_ip: limits.perDay, requests_per_sec: limits.perSecond },
  })
}

/** The agent's Online/Offline switch, as the dashboard sets it. Offline stops the AI. */
export async function setAgentOnline(api: ApiClient, agentId: string, online: boolean): Promise<void> {
  await api.put(`/agent/${agentId}`, { data: { is_active: online } })
}

/** The agent's "Let AI answer" switch. Off, every chat waits for the team. */
export async function setAiAnswers(api: ApiClient, agentId: string, enabled: boolean): Promise<void> {
  await api.put(`/agent/${agentId}`, { data: { ai_replies_enabled: enabled } })
}

/** The agent's own Offline text, saved as the agent settings save it (null = the default). */
export async function saveOfflineMessage(api: ApiClient, agentId: string, text: string | null): Promise<void> {
  await api.put(`/agent/${agentId}`, { data: { offline_message: text } })
}

/** What a channel customer gets when a teammate takes over, by default (backend DEFAULT_HANDOVER_MESSAGE). */
export const HANDOVER_NOTICE = "You're now connected with a member of our team."

/** What a channel customer is sent once when no AI will answer (backend HUMAN_ONLY_ACK). */
export const TEAM_WILL_REPLY = 'Thanks for your message. Someone from our team will reply here shortly.'

/** What an Offline agent sends once per conversation by default (backend DEFAULT_OFFLINE_MESSAGE). */
export const OFFLINE_REPLY = "We're offline right now. Leave a message and our team will reply as soon as we're back."
