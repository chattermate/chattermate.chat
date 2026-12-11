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

import channelsService, { type ChannelAccount } from '@/services/channels'
import { EMAIL_INBOX, NO_AGENT_TEXT, WHATSAPP_NUMBER, type AccountNoun } from './channelAccounts'
import { isTestNumberProblem } from './sendProblem'

const TEST_NUMBER_TEXT = "Test number: can't message your customers"

/** Channels a workspace connects several accounts of, each listed in its own dialog */
export type AccountListChannel = 'whatsapp' | 'email'

export const ACCOUNT_LIST_CHANNELS: readonly AccountListChannel[] = ['whatsapp', 'email']

export const isAccountListChannel = (channel: string): channel is AccountListChannel =>
  (ACCOUNT_LIST_CHANNELS as readonly string[]).includes(channel)

export interface AccountList {
  title: string
  intro: string
  noun: AccountNoun
  addLabel: string
  /** data-testid of the list; each row is `${rowTestid}-${external_account_id}` */
  testid: string
  rowTestid: string
  /** Why the account can't answer yet, or null when it can */
  problem: (account: ChannelAccount) => string | null
  /** What else the row says of an account that answers */
  detail: (account: ChannelAccount) => string | null
  /** What is left to do elsewhere once it is disconnected */
  afterDisconnect: (account: ChannelAccount) => string | null
  /** The row's button, naming the fix its problem needs */
  actionLabel: (account: ChannelAccount) => string
  disconnect: (accountId: string) => Promise<void>
}

export const ACCOUNT_LISTS: Record<AccountListChannel, AccountList> = {
  whatsapp: {
    title: 'WhatsApp numbers',
    intro: 'Each number is answered by one AI agent, so different numbers can go to different agents.',
    noun: WHATSAPP_NUMBER,
    addLabel: 'Add number',
    testid: 'whatsapp-numbers',
    rowTestid: 'whatsapp-number',
    problem: account => {
      if (account.needs_reconnect) return 'Access expired: reconnect to resume replies'
      if (isTestNumberProblem(account)) return TEST_NUMBER_TEXT
      if (account.send_problem) return 'Meta is blocking replies: open it for the fix'
      if (account.number_status?.state === 'test') return TEST_NUMBER_TEXT
      if (!account.agent_id) return NO_AGENT_TEXT
      return null
    },
    actionLabel: account => {
      if (account.needs_reconnect) return 'Reconnect'
      if (!account.send_problem && !account.agent_id) return 'Assign agent'
      return 'Manage'
    },
    detail: account => account.phone_app ? 'Also in the WhatsApp Business app' : null,
    afterDisconnect: account => account.phone_app
      ? 'To finish, open WhatsApp Business > Settings > Account > Business Platform and disconnect ChatterMate.'
      : null,
    disconnect: accountId => channelsService.disconnectMeta(accountId),
  },
  email: {
    title: 'Email inboxes',
    intro: 'Each inbox is answered by one AI agent, so different addresses can go to different agents.',
    noun: EMAIL_INBOX,
    addLabel: 'Add inbox',
    testid: 'email-inboxes',
    rowTestid: 'email-inbox',
    problem: account => {
      if (account.email?.state === 'waiting') {
        // Webhook inboxes are fed by a provider, not by forwarding
        return account.email.inbound_mode === 'webhook'
          ? 'No mail yet: finish the webhook setup to start answering'
          : 'No mail yet: finish forwarding to start answering'
      }
      if (!account.agent_id) return NO_AGENT_TEXT
      return null
    },
    actionLabel: account => {
      if (account.email?.state === 'waiting') return 'Finish setup'
      if (!account.agent_id) return 'Assign agent'
      return 'Manage'
    },
    detail: () => null,
    afterDisconnect: () => null,
    disconnect: accountId => channelsService.disconnectEmail(accountId),
  },
}
