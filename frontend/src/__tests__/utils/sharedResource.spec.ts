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

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createSharedResource, SHARED_FRESH_MS } from '@/utils/sharedResource'
import { notifySignedOut } from '@/utils/sessionEvents'

const deferred = <T>() => {
  let resolve!: (value: T) => void
  let reject!: (reason: Error) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

describe('createSharedResource', () => {
  const load = vi.fn<() => Promise<number>>()

  beforeEach(() => {
    vi.useFakeTimers()
    load.mockReset().mockResolvedValue(1)
  })
  afterEach(() => vi.useRealTimers())

  it('answers later pages from the last answer until it is old', async () => {
    const shared = createSharedResource(load)
    await shared.refreshIfStale()
    vi.advanceTimersByTime(SHARED_FRESH_MS - 1)
    await shared.refreshIfStale()
    expect(load).toHaveBeenCalledTimes(1)

    vi.advanceTimersByTime(1)
    await shared.refreshIfStale()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('joins a request already on its way', async () => {
    const answer = deferred<number>()
    load.mockReturnValueOnce(answer.promise)
    const shared = createSharedResource(load)

    const pages = Promise.all([shared.refreshIfStale(), shared.refreshIfStale()])
    answer.resolve(7)
    await pages

    expect(load).toHaveBeenCalledTimes(1)
    expect(shared.data.value).toBe(7)
  })

  it('keeps the newest answer when an earlier request finishes last', async () => {
    const slow = deferred<number>()
    load.mockReturnValueOnce(slow.promise).mockResolvedValueOnce(2)
    const shared = createSharedResource(load)

    const first = shared.refresh()
    await shared.refresh()
    slow.resolve(1)
    await first

    expect(shared.data.value).toBe(2)
  })

  it('lets a number set meanwhile win over a request that started before it', async () => {
    const slow = deferred<number>()
    load.mockReturnValueOnce(slow.promise)
    const shared = createSharedResource(load)

    const asked = shared.refresh()
    shared.set(9)
    slow.resolve(1)
    await asked

    expect(shared.data.value).toBe(9)
  })

  it('keeps the last answer through a failure, and the next page asks again', async () => {
    const shared = createSharedResource(load)
    await shared.refresh()

    load.mockRejectedValueOnce(new Error('503'))
    vi.advanceTimersByTime(SHARED_FRESH_MS)
    await expect(shared.refreshIfStale()).rejects.toThrow('503')
    expect(shared.data.value).toBe(1)

    load.mockResolvedValueOnce(3)
    await shared.refreshIfStale()
    expect(shared.data.value).toBe(3)
  })

  it('forgets everything on sign-out, including an answer still on its way', async () => {
    const shared = createSharedResource(load)
    await shared.refresh()
    const slow = deferred<number>()
    load.mockReturnValueOnce(slow.promise)
    const asked = shared.refresh()

    notifySignedOut()
    expect(shared.data.value).toBeNull()
    slow.resolve(5)
    await asked
    expect(shared.data.value).toBeNull()

    load.mockResolvedValueOnce(8) // the next person's own number, at once
    await shared.refreshIfStale()
    expect(shared.data.value).toBe(8)
  })
})
