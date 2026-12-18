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

import type { WhatsAppNumberChoice } from '@/services/channels'

/** The numbers a WhatsApp connect answered with when its signup can be for
 *  several (409, detail.pick_number), else null. */
export function numberChoiceIn(error: any): WhatsAppNumberChoice | null {
  const choice = error?.response?.status === 409 ? error.response.data?.detail?.pick_number : null
  return choice && typeof choice.pick_id === 'string' && Array.isArray(choice.numbers) ? choice : null
}
