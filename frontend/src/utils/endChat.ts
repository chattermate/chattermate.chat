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

interface EndChatCandidate {
  attributes?: { end_chat?: boolean } | null
}

/**
 * Whether a widget message is the one that actually ends the conversation.
 *
 * `attributes.end_chat` is the only signal for this — message_type and the
 * presence of a session_id are not. The takeover notice and form prompts are
 * ordinary conversation messages that happen to carry a real session_id, and
 * treating those as an end-chat closed live conversations the moment a human
 * agent joined.
 */
export const isEndChatMessage = (message?: EndChatCandidate | null): boolean =>
  Boolean(message?.attributes?.end_chat)
