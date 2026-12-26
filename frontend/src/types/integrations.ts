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

/** One card on Settings → Integrations. */
export interface IntegrationCard {
  id: string
  name: string
  description: string
  logo: string
  connected: boolean
  isLoading?: boolean
  siteUrl?: string
  shopDomain?: string
  teamName?: string
  comingSoon?: boolean
  category?: string
  color?: string
  /** Inline warning under the description (expired connection, sync failures). */
  warning?: string
  /** A connected account no AI agent answers; the card offers to assign one. */
  agentWarning?: string
  connectAction?: () => void
  /** What Manage opens, for a card the page has no dialog of its own for. */
  manageAction?: () => void
  disconnectAction?: () => void
  /** disconnectAction asks for confirmation itself, instead of the page. */
  confirmsDisconnect?: boolean
  /** An extra action on the connected card, alongside Manage/Disconnect. */
  extraActionLabel?: string
  extraAction?: () => void
  /** Set up outside the app (e.g. a plugin): the card links here and shows no connection state. */
  externalUrl?: string
  externalLabel?: string
}
