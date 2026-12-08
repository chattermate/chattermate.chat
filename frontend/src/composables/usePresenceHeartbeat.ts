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

import { sendHeartbeat } from '@/services/users'

// Used until the server says how often it wants to hear from us.
export const DEFAULT_HEARTBEAT_MS = 60_000

// Shared across mounts: the layout mounts again on each page, and moving
// between pages is no reason to beat early.
let intervalMs = DEFAULT_HEARTBEAT_MS
let lastBeatAt = 0

/** Test hook: forget the previous page's beats. */
export function resetHeartbeat() {
  intervalMs = DEFAULT_HEARTBEAT_MS
  lastBeatAt = 0
}

/**
 * While the dashboard is open it tells the server so, on the interval the
 * server asks for. Someone switched Online whose dashboard goes quiet (tab
 * closed, laptop asleep) stops getting handovers; the next beat after they
 * come back makes them reachable again. It never changes their online switch.
 *
 * Coming back to the tab or the network beats at once rather than waiting out
 * a timer the browser held back while the page was hidden or asleep.
 */
export function usePresenceHeartbeat() {
  let timer: ReturnType<typeof setTimeout> | null = null
  let running = false

  const clearTimer = () => {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  const beat = async () => {
    if (!running) return
    clearTimer()
    lastBeatAt = Date.now()
    try {
      const seconds = await sendHeartbeat()
      if (Number.isFinite(seconds) && seconds > 0) intervalMs = seconds * 1000
    } catch {
      // A missed beat is retried on the next one
    }
    if (running) schedule(intervalMs)
  }

  const schedule = (delayMs: number) => {
    clearTimer()
    timer = setTimeout(beat, delayMs)
  }

  const overdue = () => Date.now() - lastBeatAt >= intervalMs

  // Only when the held-back timer is late, so flicking between tabs costs nothing
  const beatOnReturn = () => {
    if (document.visibilityState === 'visible' && overdue()) void beat()
  }

  const start = () => {
    if (running) return
    running = true
    document.addEventListener('visibilitychange', beatOnReturn)
    window.addEventListener('online', beatOnReturn)
    if (overdue()) void beat()
    else schedule(lastBeatAt + intervalMs - Date.now())
  }

  const stop = () => {
    running = false
    clearTimer()
    document.removeEventListener('visibilitychange', beatOnReturn)
    window.removeEventListener('online', beatOnReturn)
  }

  return { start, stop }
}
