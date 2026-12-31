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

import type { AxiosError } from 'axios'

/** Answers that mean "this will not work for you": a poll should stop asking. */
export const PERMANENT_REFUSAL_STATUSES: ReadonlySet<number> = new Set([403, 404])

/** An error that remembers the HTTP status of the answer it came from. */
export type ErrorWithStatus = Error & { status?: number }

/**
 * The HTTP status behind a failed call: from an axios error, or from an
 * error a service rewrote with a friendlier message (see apiErrorWithStatus).
 */
export function httpStatus(error: unknown): number | undefined {
  return (error as AxiosError)?.response?.status ?? (error as ErrorWithStatus)?.status
}

/**
 * Whether asking again would get the same refusal (plan without the feature,
 * role without the right, gone). A network error or a 5xx passes and is not one.
 */
export function isPermanentRefusal(error: unknown): boolean {
  const status = httpStatus(error)
  return status !== undefined && PERMANENT_REFUSAL_STATUSES.has(status)
}
