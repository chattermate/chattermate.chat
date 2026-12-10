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

import type { ChannelAccount } from '@/services/channels'

/** The public guide to blocked WhatsApp replies: the same page every piece of
 *  the backend's advice links (whatsapp_send_problems.HELP_URL). Here for the
 *  inbox's per-message mark, which has no account in hand. */
export const WHATSAPP_BLOCKED_HELP_URL = 'https://docs.chattermate.chat/features/channels/whatsapp-replies-not-delivered'

/** A reply Meta refused because of the sending number, not the message */
export const BLOCKED_REPLY_TEXT = 'Not delivered: Meta blocked this reply'

/** Why one message didn't reach the customer, and the fix (backend
 *  app.channels.send_failures), kept on the message as delivery_advice */
export interface DeliveryAdvice {
  reason: string
  fix: string
  /** message: about this message or customer; number: every reply from the account fails */
  scope: 'message' | 'number'
  code?: string | null
  help_url: string
  action_label?: string | null
  action_url?: string | null
}

/** The advice on a message that wasn't delivered; null when it was (or an
 *  older message stored only the bare failure) */
export const deliveryAdvice = (attributes?: Record<string, any> | null): DeliveryAdvice | null =>
  attributes?.delivery_status && attributes.delivery_advice?.reason ? attributes.delivery_advice : null

/** Accounts Meta won't let send, each with its advice. Expired access comes
 *  first elsewhere: until it is reconnected nothing else can be checked. */
export const blockedAccounts = (accounts: ChannelAccount[]): ChannelAccount[] =>
  accounts.filter(a => !a.needs_reconnect && a.send_problem_advice)
