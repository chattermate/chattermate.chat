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

const sendHeartbeat = vi.fn()

vi.mock('@/services/users', () => ({ sendHeartbeat: () => sendHeartbeat() }))

import {
  DEFAULT_HEARTBEAT_MS,
  resetHeartbeat,
  usePresenceHeartbeat,
} from '@/composables/usePresenceHeartbeat'

const setVisibility = (state: DocumentVisibilityState) => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  document.dispatchEvent(new Event('visibilitychange'))
}

describe('usePresenceHeartbeat', () => {
  let heartbeat: ReturnType<typeof usePresenceHeartbeat>

  beforeEach(() => {
    vi.useFakeTimers()
    resetHeartbeat()
    sendHeartbeat.mockReset().mockResolvedValue(30)
    setVisibility('visible')
    heartbeat = usePresenceHeartbeat()
  })

  afterEach(() => {
    heartbeat.stop()
    vi.useRealTimers()
  })

  it('beats as the dashboard opens, then on the interval the server asks for', async () => {
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(29_000)
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1_000)
    expect(sendHeartbeat).toHaveBeenCalledTimes(2)
  })

  it('keeps beating after a failed beat', async () => {
    sendHeartbeat.mockRejectedValueOnce(new Error('offline'))
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(0)
    await vi.advanceTimersByTimeAsync(DEFAULT_HEARTBEAT_MS)
    expect(sendHeartbeat).toHaveBeenCalledTimes(2)
  })

  it('falls back to its own interval when the server gives none', async () => {
    sendHeartbeat.mockResolvedValue(undefined)
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(DEFAULT_HEARTBEAT_MS - 1)
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(sendHeartbeat).toHaveBeenCalledTimes(2)
  })

  it('stops beating once the dashboard closes', async () => {
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(0)
    heartbeat.stop()
    await vi.advanceTimersByTimeAsync(10 * DEFAULT_HEARTBEAT_MS)
    setVisibility('visible')
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)
  })

  it('does not beat early when the layout mounts again on the next page', async () => {
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(10_000)
    heartbeat.stop()

    const nextPage = usePresenceHeartbeat()
    nextPage.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(20_000)
    expect(sendHeartbeat).toHaveBeenCalledTimes(2)
    nextPage.stop()
  })

  it('beats at once on coming back to a tab whose beat is overdue', async () => {
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(0)
    setVisibility('hidden')
    // The browser held the timer back while the tab was hidden or asleep
    vi.setSystemTime(Date.now() + 5 * 60_000)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(sendHeartbeat).toHaveBeenCalledTimes(2)
  })

  it('does not beat on flicking between tabs', async () => {
    heartbeat.start()
    await vi.advanceTimersByTimeAsync(0)
    setVisibility('hidden')
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(sendHeartbeat).toHaveBeenCalledTimes(1)
  })
})
