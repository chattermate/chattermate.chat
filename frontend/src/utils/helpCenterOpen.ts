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

import type { HelpCenterOpenTarget } from '@/types/faq'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

function single(value: unknown): string | null {
  const first = Array.isArray(value) ? value[0] : value
  return typeof first === 'string' ? first : null
}

/**
 * The help center and page in a /help-center/open link, which a help center
 * open only to the org's own team sends signed-out visitors to. Null when the
 * link names no help center. A return path that isn't a path on the site is
 * dropped (the server checks it again), so the member lands on its home page.
 */
export function parseHelpCenterOpenTarget(query: Record<string, unknown>): HelpCenterOpenTarget | null {
  const helpCenterId = single(query.hc)
  if (!helpCenterId || !UUID.test(helpCenterId)) return null
  const returnTo = single(query.return_to)
  const onTheSite = !!returnTo && returnTo.startsWith('/') && !returnTo.startsWith('//') && !returnTo.includes('\\')
  return { helpCenterId, returnTo: onTheSite ? returnTo : null }
}
