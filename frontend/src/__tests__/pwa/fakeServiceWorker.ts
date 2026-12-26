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

import { vi } from 'vitest'

/** A service worker whose state the test drives. */
export const fakeWorker = (state: ServiceWorkerState) => {
  const listeners = new Set<() => void>()
  return {
    state,
    addEventListener: (_: string, fn: () => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: () => void) => listeners.delete(fn),
    become(next: ServiceWorkerState) {
      this.state = next
      listeners.forEach((fn) => fn())
    },
  }
}

type FakeWorker = ReturnType<typeof fakeWorker>

/** A registration with an update check that finds nothing new by default. */
export const fakeRegistration = (workers: { waiting?: FakeWorker; installing?: FakeWorker }) => ({
  waiting: workers.waiting ?? null,
  installing: workers.installing ?? null,
  update: vi.fn((): Promise<void> => Promise.resolve()),
  /**
   * The installed worker takes the waiting one's place. As in Chrome and
   * Safari, the old one is redundant before the slot changes hands.
   */
  finishInstall() {
    const installed = this.installing
    this.waiting?.become('redundant')
    setTimeout(() => {
      this.waiting = installed
      this.installing = null
      installed?.become('installed')
    })
  },
})
