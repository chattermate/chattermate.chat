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

import api from './api'
import { apiPath } from '@/config/api'
import type { ServerSignupSession, SignupChannel } from '@/utils/metaSdk'

// Types
export type ChannelType =
  | 'web'
  | 'telegram'
  | 'whatsapp'
  | 'messenger'
  | 'instagram'
  | 'slack'
  | 'email'
  | 'sms'
  | 'line'
  | 'api'

export interface SmsProviderField {
  key: string
  label: string
  secret: boolean
  optional: boolean
}

export interface SmsProviderInfo {
  name: string
  label: string
  fields: SmsProviderField[]
}

/**
 * Meta reviews every template; only APPROVED ones can be sent. The backend
 * passes Graph's value through verbatim and Meta adds statuses over time
 * (PENDING_DELETION, IN_APPEAL, FLAGGED, ...), so this list is the common set,
 * not an exhaustive one — treat any unlisted status as "cannot send".
 */
export type TemplateStatus =
  | 'APPROVED'
  | 'PENDING'
  | 'REJECTED'
  | 'PAUSED'
  | 'DISABLED'
  | (string & {})

export type TemplateCategory = 'MARKETING' | 'UTILITY' | 'AUTHENTICATION'

/** One piece of a template — the BODY carries the text and its {{n}} variables. */
export interface TemplateComponent {
  type: string
  text?: string
  format?: string
  [key: string]: unknown
}

export interface WhatsAppTemplate {
  id?: string
  name: string
  status?: TemplateStatus
  category?: TemplateCategory
  language?: string
  components?: TemplateComponent[]
}

/**
 * Whether the WhatsApp connect UI can offer Embedded Signup. Everything but
 * `enabled` is null when it can't — a self-hoster has no ChatterMate Meta app
 * to onboard under, and the plan check stays on the server.
 */
export interface EmbeddedSignupConfig {
  enabled: boolean
  config_id: string | null
  /** Messenger only: the business-portfolio login, for Pages the person has no role on */
  business_config_id?: string | null
  app_id: string | null
  graph_version: string
  /** Where Facebook's login dialog is opened */
  dialog_base?: string
}

/** A Facebook Page offered in the Messenger signup picker (no token — that
 * stays sealed in signup_token on the server). */
export interface MessengerSignupPage {
  id: string
  name: string
}

export interface MessengerSignupPages {
  pages: MessengerSignupPage[]
  /** Opaque blob carrying the Pages' access tokens back to the connect step */
  signup_token: string
  /** Why a Page ticked in Meta's popup isn't in the list, and the fix */
  unavailable_notice?: string | null
}

/** ready; connected (here: choosing it reconnects it); elsewhere (another workspace's); not_verified */
export type WhatsAppNumberState = 'ready' | 'connected' | 'elsewhere' | 'not_verified'

/** A number a WhatsApp signup can be for (backend services/whatsapp_number_pick). */
export interface WhatsAppNumberOption {
  id: string
  number: string
  name: string
  /** Its WhatsApp Business Account's name, to tell numbers on several apart */
  account: string
  status: WhatsAppNumberState
  name_in_review: boolean
}

/** A signup that can be for several numbers: the customer chooses one, by pick_id. */
export interface WhatsAppNumberChoice {
  pick_id: string
  numbers: WhatsAppNumberOption[]
}

/** How a one-click login the server finishes is going (backend api/channels/meta_signups). */
export type MetaSignupStatus =
  | { status: 'waiting' | 'finishing' }
  | { status: 'connected'; account: ChannelAccount }
  | { status: 'failed'; error: string }
  | ({ status: 'pick_page' } & MessengerSignupPages)
  | ({ status: 'pick_number' } & WhatsAppNumberChoice)

/** The person's last login, for a page that kept nothing (a phone reloaded it). */
export type LatestMetaSignup = MetaSignupStatus & {
  state: string
  channel: SignupChannel
  account_id: string | null
  redirect_uri: string
}

/** Starting a login the server is to finish. */
export interface MetaSignupStart {
  channel: SignupChannel
  redirect_uri: string
  account_id?: string | null
  /** An extension's other way through it, with what was chosen for it */
  variant?: string | null
  params?: Record<string, unknown>
  /** This page, for Meta's window's way back */
  path?: string
}

/** How to fix what stops a number sending (backend whatsapp_send_problems) */
export interface SendProblemAdvice {
  /** Meta's error code, e.g. 141006 */
  code?: string | null
  title: string
  /** "This is a setting in your Meta account, not a ChatterMate issue." */
  meta_side: string
  /** Meta's own words */
  meta_message: string
  steps: string[]
  notes: string[]
  action_label: string
  action_url: string
  help_url: string
  /** The fix ends with reconnecting the number in ChatterMate */
  reconnect: boolean
}

/** What a WhatsApp number can do (backend whatsapp_number_status) */
export interface NumberStatus {
  state: 'ready' | 'test' | 'pending' | 'limited' | 'blocked'
  headline: string
  details: string[]
  test_number: boolean
  quality_rating?: string | null
  messaging_limit_tier?: string | null
  name_status?: string | null
  display_phone_number?: string | null
  checked_at?: string | null
}

export interface ChannelAccount {
  id: string
  channel_type: ChannelType
  external_account_id: string
  display_name?: string
  is_active: boolean
  agent_id?: string | null   // null: no agent answers this account
  created_at?: string
  /** For email/SMS/LINE and Meta accounts from the customer's own app: the
   *  webhook URL to configure on the provider */
  webhook_url?: string
  /** The platform refused this account's credentials; replies fail until it is reconnected */
  needs_reconnect?: boolean
  /** WhatsApp: why Meta won't let this number send, in Meta's words */
  send_problem?: string | null
  /** What to do about send_problem, from the backend's single mapping */
  send_problem_advice?: SendProblemAdvice | null
  /** WhatsApp: what the number can do, from Meta (null until read) */
  number_status?: NumberStatus | null
  /** WhatsApp: the owner also answers on this number in the WhatsApp Business app */
  phone_app?: boolean
  /** Meta accounts from the customer's own app: the verify token Meta asks for */
  webhook_verify_token?: string
  /** WhatsApp from the customer's own app: whether Meta took our callback */
  webhook_auto_configured?: boolean
  /** Slack: each top-level DM starts its own conversation, answered in its thread */
  dm_threads?: boolean
  /** Slack: installed before the app asked for some of its permissions; a
   *  reconnect grants them (following channel threads needs them) */
  permissions_outdated?: boolean
  /** Email: how mail reaches the inbox and whether it has (admins only) */
  email?: EmailStatus | null
}

/** Email inbox setup state, from GET /channels/email/{id}/status */
export interface EmailStatus {
  /** hosted: the user forwards mail to forward_address; webhook: a provider posts to webhook_url */
  inbound_mode: 'hosted' | 'webhook'
  forward_address?: string | null
  webhook_url?: string | null
  /** receiving: a forwarding test came through; waiting: not yet; null: not tracked */
  state?: 'receiving' | 'waiting' | null
  verified_at?: string | null
  last_inbound_at?: string | null
  /** The forwarding test proved this org controls the address */
  address_verified: boolean
  /** A forwarding test in flight */
  check?: { sent_at?: string | null; expires_at?: string | null } | null
  /** A confirmation code the mail provider (Gmail) sent to the forwarding address */
  forward_code?: {
    code?: string | null
    confirm_url?: string | null
    confirmed_at?: string | null
    message?: string | null
    provider: string
    received_at: string
  } | null
  send_mode: 'smtp' | 'hosted' | 'platform'
  /** What customers see replies come from */
  from_address: string
  reply_to?: string | null
  /** Something to fix: sender_rewritten | address_taken */
  hint?: string | null
  hosting_available: boolean
}

/** A forwarding address's name, checked: from GET /channels/email/address-name */
export interface EmailAddressName {
  /** Cleaned; '' when there is nothing to name it by (it gets random characters) */
  name: string
  address: string
  available: boolean
  /** The support address's earlier address, which it gets back */
  kept: boolean
  /** Issued with a few random characters after the name */
  suffixed: boolean
  reason?: string | null
  message?: string | null
  suggestion?: string | null
}

/** Own outbound SMTP for an email inbox */
export interface EmailSmtpFields {
  smtp_host?: string
  smtp_port?: number
  smtp_username?: string
  smtp_password?: string
  from_email?: string
}

const channelsService = {
  /** All connected messaging channel accounts for the organization */
  async listAccounts(): Promise<ChannelAccount[]> {
    const response = await api.get('/channels/accounts')
    return response.data
  },

  /** The plan's limit per capped channel ({ whatsapp: 2 }); null = no limit. */
  async getAccountLimits(): Promise<Partial<Record<ChannelType, number | null>>> {
    const response = await api.get('/channels/limits')
    return response.data
  },

  /**
   * The WhatsApp numbers an outbound conversation can be sent FROM.
   *
   * Both entry points want this exact question answered, and each was asking
   * it by fetching the whole account list and applying the same filter. It
   * resolves to [] rather than throwing: a surface that cannot list accounts
   * should hide its entry point, not break the page around it.
   */
  async listActiveWhatsAppAccounts(): Promise<ChannelAccount[]> {
    try {
      const accounts = await this.listAccounts()
      return accounts.filter(
        (account) => account.channel_type === 'whatsapp' && account.is_active,
      )
    } catch {
      return []
    }
  },

  /** Connect a Telegram bot by token; backend validates and registers the webhook */
  async connectTelegram(botToken: string): Promise<ChannelAccount> {
    const response = await api.post('/channels/telegram', { bot_token: botToken })
    return response.data
  },

  async disconnectTelegram(accountId: string): Promise<void> {
    await api.delete(`/channels/telegram/${accountId}`)
  },

  /** Connect a WhatsApp Cloud API number (manual credentials from a Meta app) */
  async connectWhatsApp(payload: {
    phone_number_id: string
    access_token: string
    waba_id?: string
    app_secret?: string
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/whatsapp', payload)
    return response.data
  },

  /** Whether to offer a Meta login flow for this channel, and the ids the SDK needs */
  async getEmbeddedSignupConfig(channel: SignupChannel = 'whatsapp'): Promise<EmbeddedSignupConfig> {
    const response = await api.get('/channels/meta/embedded-signup-config', { params: { channel } })
    return response.data
  },

  /** Finish an Embedded Signup: the backend trades the code for the token */
  async connectWhatsAppEmbeddedSignup(payload: {
    code: string
    /** Meta's popup names them when its message reaches us; otherwise the server reads them */
    waba_id?: string
    phone_number_id?: string
    /** The callback of a signup run in our own popup, which the code is bound to */
    redirect_uri?: string
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/whatsapp/embedded-signup', payload)
    return response.data
  },

  /** Connect a Facebook Page for Messenger (manual page token) */
  async connectMessenger(payload: {
    page_id: string
    page_access_token: string
    app_secret?: string
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/messenger', payload)
    return response.data
  },

  /** Step 1 of Facebook Login for Business: trade the code for the Pages the
   * customer can connect. Their tokens stay sealed in signup_token. */
  async listMessengerSignupPages(code: string, redirectUri: string): Promise<MessengerSignupPages> {
    const response = await api.post('/channels/meta/messenger/signup/pages', {
      code,
      redirect_uri: redirectUri,
    })
    return response.data
  },

  /** Step 2: connect the picked Page; the backend uses the token it sealed, not ours */
  /** Connect the number chosen from a WhatsApp signup's (only one it offered). */
  async connectPickedWhatsAppNumber(payload: { pick_id: string; phone_number_id: string }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/whatsapp/signup/number', payload)
    return response.data
  },

  async connectMessengerSignup(payload: { signup_token: string; page_id: string }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/messenger/signup/connect', payload)
    return response.data
  },

  /** Connect an Instagram account via Instagram Login. One account per login,
   * so unlike Messenger this is a single step with nothing to pick. */
  /** Note a one-click login opening, for the server to finish whatever happens to this page. */
  async startMetaSignup(state: string, body: MetaSignupStart): Promise<void> {
    await api.post(`/channels/meta/signups/${state}`, body)
  },

  /** How a login the server finishes is going; null once it isn't kept. */
  async metaSignupStatus(state: string): Promise<MetaSignupStatus | null> {
    try {
      return (await api.get<MetaSignupStatus>(`/channels/meta/signups/${state}`)).data
    } catch (error: any) {
      if (error?.response?.status === 404) return null
      throw error
    }
  },

  /** What Meta's window said about the WhatsApp number it set up. */
  async tellMetaSignup(state: string, session: ServerSignupSession): Promise<void> {
    await api.post(`/channels/meta/signups/${state}/session`, session)
  },

  /** What Meta's window brought back, heard here: the server keeps the first one it gets. */
  async deliverMetaSignup(state: string, result: { code: string | null; error: string | null }): Promise<void> {
    await api.post(`/channels/meta/signup-results/${state}`, result)
  },

  /** The person's last login, while it is kept and its end unseen; null when there is none. */
  async latestMetaSignup(): Promise<LatestMetaSignup | null> {
    try {
      return (await api.get<LatestMetaSignup>('/channels/meta/signups/latest')).data
    } catch (error: any) {
      if (error?.response?.status === 404) return null
      throw error
    }
  },

  /** How the login went has been shown. */
  async forgetMetaSignup(state: string): Promise<void> {
    await api.delete(`/channels/meta/signups/${state}`)
  },

  async connectInstagramLogin(code: string, redirectUri: string): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/instagram/login/connect', {
      code,
      redirect_uri: redirectUri,
    })
    return response.data
  },

  /** Connect an Instagram professional account (via its linked page token) */
  async connectInstagram(payload: {
    ig_id: string
    page_access_token: string
    app_secret?: string
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/meta/instagram', payload)
    return response.data
  },

  /** Disconnect any Meta channel account (WhatsApp/Messenger/Instagram) */
  async disconnectMeta(accountId: string): Promise<void> {
    await api.delete(`/channels/meta/${accountId}`)
  },

  /** Templates on a WhatsApp number's Business Account, in every status */
  /** Read the number's status from Meta again (reuses a read from the last few minutes) */
  async refreshNumberStatus(accountId: string): Promise<ChannelAccount> {
    const response = await api.post(`/channels/accounts/${accountId}/number-status`)
    return response.data
  },

  async listWhatsAppTemplates(accountId: string): Promise<WhatsAppTemplate[]> {
    const response = await api.get(`/channels/meta/whatsapp/${accountId}/templates`)
    return response.data
  },

  /**
   * Where to write a template: Meta's Template Library, deep-linked to this
   * number's Business Account. Templates are authored there, not here — Meta's
   * library holds ~150 pre-written, pre-localised templates shaped to pass its
   * own review, which a form of ours could only ever approximate badly.
   */
  async getWhatsAppTemplateLibraryUrl(accountId: string): Promise<string> {
    const response = await api.get(`/channels/meta/whatsapp/${accountId}/template-library`)
    return response.data.url
  },

  /**
   * Start a WhatsApp conversation with a phone number via an approved
   * Utility/Authentication template. Returns the session to open in the
   * inbox; a reply lands there and the AI answers with the template as
   * context. customer_id links to a person picked from People.
   */
  async startWhatsAppConversation(
    accountId: string,
    payload: {
      to: string
      template_name: string
      language?: string
      components?: TemplateComponent[]
      customer_id?: string
      customer_name?: string
    },
  ): Promise<{ session_id: string }> {
    const response = await api.post(`/channels/meta/whatsapp/${accountId}/conversations`, payload)
    return response.data
  },

  /** Send an approved template to reopen a conversation whose 24h window closed */
  async sendWhatsAppTemplate(
    accountId: string,
    payload: {
      session_id: string
      template_name: string
      language?: string
      components?: TemplateComponent[]
    },
  ): Promise<{ status: string; external_message_id?: string }> {
    const response = await api.post(`/channels/meta/whatsapp/${accountId}/send-template`, payload)
    return response.data
  },

  /** Connect a support inbox. Optional SMTP fields send replies from the
   *  inbox's own domain; omit them to use the default sender. */
  async connectEmail(payload: EmailSmtpFields & {
    inbound_address: string
    display_name?: string
    inbound_mode?: 'hosted' | 'webhook'
    address_name?: string
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/email', payload)
    return response.data
  },

  /** The forwarding address an inbox would get: `name` checked, or the one it
   *  would be given. 404 when the server has no forwarding addresses. */
  async checkEmailAddressName(params: { inbound_address?: string; name?: string }): Promise<EmailAddressName> {
    const response = await api.get('/channels/email/address-name', { params })
    return response.data
  },

  async getEmailStatus(accountId: string): Promise<EmailStatus> {
    const response = await api.get(`/channels/email/${accountId}/status`)
    return response.data
  },

  /** Email the support address a test that should come back through forwarding */
  async sendEmailCheck(accountId: string): Promise<{ sent_to: string; expires_at: string }> {
    const response = await api.post(`/channels/email/${accountId}/check`)
    return response.data
  },

  /** Send replies through the inbox's own SMTP ('smtp') or the default sender ('default') */
  async setEmailSending(accountId: string, payload: EmailSmtpFields & { mode: 'smtp' | 'default' }): Promise<ChannelAccount> {
    const response = await api.put(`/channels/email/${accountId}/sending`, payload)
    return response.data
  },

  async disconnectEmail(accountId: string): Promise<void> {
    await api.delete(`/channels/email/${accountId}`)
  },

  /** Available SMS providers + the credential fields each needs */
  async listSmsProviders(): Promise<SmsProviderInfo[]> {
    const response = await api.get('/channels/sms/providers')
    return response.data
  },

  /** Connect an SMS number through a chosen provider */
  async connectSms(payload: {
    provider: string
    phone_number: string
    credentials: Record<string, string>
  }): Promise<ChannelAccount> {
    const response = await api.post('/channels/sms', payload)
    return response.data
  },

  async disconnectSms(accountId: string): Promise<void> {
    await api.delete(`/channels/sms/${accountId}`)
  },

  /** Connect a LINE Official Account */
  async connectLine(payload: { channel_secret: string; channel_access_token: string }): Promise<ChannelAccount> {
    const response = await api.post('/channels/line', payload)
    return response.data
  },

  async disconnectLine(accountId: string): Promise<void> {
    await api.delete(`/channels/line/${accountId}`)
  },

  /** Browser URL that starts the Slack OAuth install (redirects to Slack) */
  getSlackInstallUrl(): string {
    return apiPath('/channels/slack/install')
  },

  async disconnectSlack(accountId: string): Promise<void> {
    await api.delete(`/channels/slack/${accountId}`)
  },

  /** Slack: answer each top-level DM in its own thread as a separate conversation */
  async setSlackDmThreads(accountId: string, dmThreads: boolean): Promise<ChannelAccount> {
    const response = await api.patch(`/channels/slack/${accountId}/settings`, { dm_threads: dmThreads })
    return response.data
  },

  /** Route a connected account to an AI agent */
  async setAccountAgent(accountId: string, agentId: string, isActive = true): Promise<ChannelAccount> {
    const response = await api.post(`/channels/agent-config/${accountId}`, {
      agent_id: agentId,
      is_active: isActive,
    })
    return response.data
  },

  async clearAccountAgent(accountId: string): Promise<void> {
    await api.delete(`/channels/agent-config/${accountId}`)
  },
}

export default channelsService
