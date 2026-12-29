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

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { activateNewestWorker } from '@/pwa/applyUpdate'
import { fakeRegistration, fakeWorker } from './fakeServiceWorker'

const INSTALL_TIMEOUT_MS = 45000
const REPLACEMENT_SETTLE_MS = 1000

/** Runs it and reports whether it has finished yet. */
const start = (registration: ReturnType<typeof fakeRegistration>, skipWaiting = vi.fn().mockResolvedValue(undefined)) => {
  const run = { done: false, skipWaiting }
  void activateNewestWorker(registration as unknown as ServiceWorkerRegistration, skipWaiting).then(() => {
    run.done = true
  })
  return run
}

const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms)

describe('activateNewestWorker', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('waits for a slow activation, however long it takes', async () => {
    const waiting = fakeWorker('installed')
    const run = start(fakeRegistration({ waiting }))

    await tick(120000)
    expect(run.skipWaiting).toHaveBeenCalledTimes(1)
    expect(run.done).toBe(false)

    waiting.become('activating')
    await tick()
    expect(run.done).toBe(false)

    waiting.become('activated')
    await tick()
    expect(run.done).toBe(true)
  })

  it('lets a worker that is still installing replace the waiting one', async () => {
    const [v2, v3] = [fakeWorker('installed'), fakeWorker('installing')]
    const registration = fakeRegistration({ waiting: v2, installing: v3 })
    const run = start(registration)

    await tick(10000)
    expect(run.skipWaiting).not.toHaveBeenCalled()

    registration.finishInstall()
    await tick()
    expect(run.skipWaiting).toHaveBeenCalledTimes(1)

    v3.become('activated')
    await tick()
    expect(run.done).toBe(true)
  })

  it('finds a release this tab has not heard of yet', async () => {
    const [v2, v3] = [fakeWorker('installed'), fakeWorker('installing')]
    const registration = fakeRegistration({ waiting: v2 })
    registration.update.mockImplementation(async () => {
      registration.installing = v3
    })
    const run = start(registration)

    await tick()
    expect(registration.update).toHaveBeenCalled()
    expect(run.skipWaiting).not.toHaveBeenCalled()

    registration.finishInstall()
    await tick()
    expect(run.skipWaiting).toHaveBeenCalledTimes(1)
  })

  it('uses the installed build when the newer one takes too long', async () => {
    const waiting = fakeWorker('installed')
    const run = start(fakeRegistration({ waiting, installing: fakeWorker('installing') }))

    await tick(INSTALL_TIMEOUT_MS - 1)
    expect(run.skipWaiting).not.toHaveBeenCalled()
    await tick(1)
    expect(run.skipWaiting).toHaveBeenCalledTimes(1)

    waiting.become('activated')
    await tick()
    expect(run.done).toBe(true)
  })

  it('uses the installed build when the newer one fails to install', async () => {
    const installing = fakeWorker('installing')
    const registration = fakeRegistration({ waiting: fakeWorker('installed'), installing })
    const run = start(registration)

    registration.installing = null
    installing.become('redundant')
    await tick()

    expect(run.skipWaiting).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['fails', () => Promise.reject(new Error('offline'))],
    ['never answers', () => new Promise<void>(() => {})],
  ])('uses the installed build when the update check %s', async (_, check) => {
    const registration = fakeRegistration({ waiting: fakeWorker('installed') })
    registration.update.mockImplementation(check)
    const run = start(registration)

    await tick(5000)

    expect(run.skipWaiting).toHaveBeenCalledTimes(1)
  })

  it('moves on to the worker that replaces the one it was activating', async () => {
    const v3 = fakeWorker('installing')
    const registration = fakeRegistration({ waiting: fakeWorker('installed') })
    const run = start(registration)
    await tick()

    registration.installing = v3
    registration.finishInstall()
    await tick(REPLACEMENT_SETTLE_MS)
    expect(run.skipWaiting).toHaveBeenCalledTimes(2)
    expect(run.done).toBe(false)

    v3.become('activated')
    await tick()
    expect(run.done).toBe(true)
  })

  it('finishes when the worker is thrown away and nothing replaces it', async () => {
    const waiting = fakeWorker('installed')
    const run = start(fakeRegistration({ waiting }))
    await tick()

    waiting.become('redundant')
    await tick(REPLACEMENT_SETTLE_MS)

    expect(run.done).toBe(true)
  })

  it('finishes at once when another tab already applied the update', async () => {
    const run = start(fakeRegistration({}))
    await tick()

    expect(run.skipWaiting).not.toHaveBeenCalled()
    expect(run.done).toBe(true)
  })
})
