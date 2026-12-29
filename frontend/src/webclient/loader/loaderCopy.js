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

// The loader's own words on the customer's page: launcher labels, the loading shell
// and the error card. English here; the widget sends its language's words with its
// look (CUSTOMIZATION_UPDATE `copy`), which the look cache keeps for the next visit.
// `{host}` stands for the page's host name.

export const ENGLISH_LOADER_COPY = {
  openChat: 'Open chat',
  closeChat: 'Close chat',
  chat: 'Chat',
  loadingChat: 'Loading chat…',
  dismiss: 'Dismiss',
  chatUnavailable: 'Chat Unavailable',
  notConfigured: 'This chat widget is not currently configured. Please contact the website administrator to enable chat support.',
  unavailableRetry: 'Chat is unavailable right now. Please try again later.',
  blockedByPolicy: 'Chat couldn’t load on “{host}”: this page’s Content-Security-Policy blocks it. The site owner can allow it in the policy’s frame-src.',
  couldNotLoad: 'Chat couldn’t load on “{host}”. If the widget is limited to certain domains, add this one in its settings; otherwise check the widget ID.',
  poweredBy: 'Powered by ChatterMate',
}

const MAX_TEXT = 400

// Only the known keys, as short strings; anything else keeps English. The copy comes
// from our own frame, but the cache sits in the customer's storage.
export function pickLoaderCopy(copy) {
  const picked = { ...ENGLISH_LOADER_COPY }
  if (!copy || typeof copy !== 'object' || Array.isArray(copy)) return picked
  for (const key of Object.keys(ENGLISH_LOADER_COPY)) {
    const value = copy[key]
    if (typeof value === 'string' && value.trim() && value.length <= MAX_TEXT) picked[key] = value
  }
  return picked
}

export function withHost(text, host) {
  return text.split('{host}').join(host)
}
