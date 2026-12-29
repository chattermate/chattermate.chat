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
 * What an extension of the ticket page (moduleImports.ticketExtras) tells the
 * page about the ticket on it. Without one, the page is as DEFAULT_TICKET_PAGE.
 */
export interface TicketPageState {
  /** Why nothing but comments can change, or null */
  readOnly: string | null
  /** The extension shows the description's text, formatted, in place of ours */
  formatsDescription: boolean
  /** The extension shows the answer that resolving sends, in place of the message box */
  hasAnswer: boolean
  /** Who that answer goes to, when not just the ticket's customer */
  recipient: string | null
  /** Saves what is typed but not saved yet; false keeps the ticket from being resolved */
  beforeResolve: (() => Promise<boolean>) | null
}

export const DEFAULT_TICKET_PAGE: TicketPageState = {
  readOnly: null,
  formatsDescription: false,
  hasAnswer: false,
  recipient: null,
  beforeResolve: null,
}
