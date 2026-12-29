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

import type { PersonListItem } from '@/types/people'

/** What to call someone known only by their id in the business's own system. */
export function externalIdName(externalId?: string | null): string {
  return externalId ? `Customer ${externalId}` : ''
}

/** A person's name in People: the best thing we know about them. */
export function personName(
  person: Pick<PersonListItem, 'name' | 'email' | 'external_id' | 'is_anonymous'>,
): string {
  if (person.name) return person.name
  if (person.is_anonymous) return 'Anonymous visitor'
  return person.email || externalIdName(person.external_id) || '—'
}
