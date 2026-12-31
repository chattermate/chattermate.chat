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

import { describe, expect, it } from 'vitest'
import { httpStatus, isPermanentRefusal } from '@/utils/apiRefusal'
import { apiErrorWithStatus } from '@/utils/apiError'

const axiosError = (status: number, detail?: string) =>
  Object.assign(new Error('Request failed'), { response: { status, data: { detail } } })

describe('isPermanentRefusal', () => {
  it.each([403, 404])('stops on %i', (status) => {
    expect(isPermanentRefusal(axiosError(status))).toBe(true)
  })

  it.each([400, 401, 429, 500, 502, 503])('lets %i pass', (status) => {
    expect(isPermanentRefusal(axiosError(status))).toBe(false)
  })

  it('lets a network error, and anything without a status, pass', () => {
    expect(isPermanentRefusal(new Error('Network Error'))).toBe(false)
    expect(isPermanentRefusal(undefined)).toBe(false)
    expect(isPermanentRefusal('boom')).toBe(false)
  })

  it('still sees the status once a service rewrote the message', () => {
    const rewritten = apiErrorWithStatus(axiosError(403, 'Your plan does not include tickets'), 'Failed')
    expect(rewritten.message).toBe('Your plan does not include tickets')
    expect(httpStatus(rewritten)).toBe(403)
    expect(isPermanentRefusal(rewritten)).toBe(true)
  })

  it('keeps no status for a call that got no answer', () => {
    const rewritten = apiErrorWithStatus(new Error('Network Error'), 'Failed to load tickets')
    expect(rewritten.message).toBe('Failed to load tickets')
    expect(rewritten.status).toBeUndefined()
    expect(isPermanentRefusal(rewritten)).toBe(false)
  })
})
