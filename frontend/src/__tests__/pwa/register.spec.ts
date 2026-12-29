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
import { fakeRegistration, fakeWorker } from './fakeServiceWorker'

const mocks = vi.hoisted(() => {
  const toast = vi.fn(() => 'toast-id') as ReturnType<typeof vi.fn> & {
    dismiss: unknown
    loading: unknown
  }
  toast.dismiss = vi.fn()
  toast.loading = vi.fn(() => 'progress-id')
  return { toast, registerSW: vi.fn() }
})

vi.mock('vue-sonner', () => ({ toast: mocks.toast }))
vi.mock('virtual:pwa-register', () => ({ registerSW: mocks.registerSW }))

type RegisterOptions = {
  immediate?: boolean
  onNeedRefresh?: () => void
  onNeedReload?: () => void
}

const STALLED_MS = 60000

const reload = vi.fn()
let waiting: ReturnType<typeof fakeWorker>
let registerOptions: RegisterOptions

/** Let every pending lazy import of vue-sonner finish. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 50))

/** Show the update prompt and return the action the Reload button runs. */
async function clickableUpdateAction(updateSW: () => Promise<void>) {
  mocks.registerSW.mockImplementation((opts: RegisterOptions) => {
    registerOptions = opts
    return updateSW
  })

  const { setupPWA } = await import('@/pwa/register')
  setupPWA()
  registerOptions.onNeedRefresh?.()

  // promptForUpdate imports vue-sonner lazily — let that microtask settle.
  await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalled())
  const toastOptions = mocks.toast.mock.calls[0][1] as {
    action: { onClick: () => void }
  }
  return toastOptions.action.onClick
}

describe('PWA update prompt', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.resetModules()
    waiting = fakeWorker('installed')

    Object.defineProperty(navigator, 'serviceWorker', {
      value: {
        getRegistration: vi.fn().mockResolvedValue(fakeRegistration({ waiting })),
        getRegistrations: vi.fn().mockResolvedValue([]),
        ready: new Promise(() => {}),
        addEventListener: vi.fn(),
      },
      configurable: true,
    })

    Object.defineProperty(window, 'location', {
      value: { pathname: '/', reload },
      configurable: true,
      writable: true,
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('does not reload while the new worker is still activating', async () => {
    // Regression: updateSW only posts SKIP_WAITING and resolves within a tick,
    // and the takeover can take longer than any timer allows for. A reload
    // before it is answered by the OLD worker: the old build comes back.
    const updateSW = vi.fn().mockResolvedValue(undefined)
    const onClick = await clickableUpdateAction(updateSW)

    vi.useFakeTimers()
    onClick()
    await vi.advanceTimersByTimeAsync(STALLED_MS * 2)
    expect(updateSW).toHaveBeenCalled()
    expect(reload).not.toHaveBeenCalled()

    waiting.become('activated')
    await vi.advanceTimersByTimeAsync(0)
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('reloads once when both takeover signals arrive', async () => {
    const onClick = await clickableUpdateAction(vi.fn().mockResolvedValue(undefined))

    vi.useFakeTimers()
    onClick()
    await vi.advanceTimersByTimeAsync(0)
    registerOptions.onNeedReload?.()
    waiting.become('activated')
    await vi.advanceTimersByTimeAsync(STALLED_MS)

    expect(reload).toHaveBeenCalledTimes(1)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
  })

  it('offers another try when the worker never takes over', async () => {
    const updateSW = vi.fn().mockResolvedValue(undefined)
    const onClick = await clickableUpdateAction(updateSW)

    vi.useFakeTimers()
    onClick()
    await vi.advanceTimersByTimeAsync(STALLED_MS - 1)
    expect(mocks.toast).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(mocks.toast.dismiss).toHaveBeenCalledWith('progress-id')
    expect(mocks.toast).toHaveBeenCalledTimes(2)

    const { action } = mocks.toast.mock.calls[1][1] as { action: { onClick: () => void } }
    action.onClick()
    await vi.advanceTimersByTimeAsync(0)
    expect(updateSW).toHaveBeenCalledTimes(2)
    expect(reload).not.toHaveBeenCalled()

    waiting.become('activated')
    await vi.advanceTimersByTimeAsync(0)
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('offers another try when the update cannot be applied at all', async () => {
    const onClick = await clickableUpdateAction(vi.fn().mockResolvedValue(undefined))
    vi.mocked(navigator.serviceWorker.getRegistration).mockRejectedValue(new Error('denied'))
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})

    onClick()

    await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalledTimes(2))
    expect(reload).not.toHaveBeenCalled()
    error.mockRestore()
  })

  it('shows one prompt however many new workers are announced', async () => {
    // A tab woken after several deploys hears onNeedRefresh once per worker,
    // and twice for one another tab installed (installed + waiting); each used
    // to stack its own toast.
    const updateSW = vi.fn().mockResolvedValue(undefined)
    let options: RegisterOptions = {}
    mocks.registerSW.mockImplementation((opts: RegisterOptions) => {
      options = opts
      return updateSW
    })
    const { setupPWA } = await import('@/pwa/register')
    setupPWA()

    options.onNeedRefresh?.()
    options.onNeedRefresh?.()
    await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalled())
    options.onNeedRefresh?.()
    await settle()

    expect(mocks.toast).toHaveBeenCalledTimes(1)
  })

  it('prompts again for a later deploy once the prompt was closed', async () => {
    const updateSW = vi.fn().mockResolvedValue(undefined)
    let options: RegisterOptions = {}
    mocks.registerSW.mockImplementation((opts: RegisterOptions) => {
      options = opts
      return updateSW
    })
    const { setupPWA } = await import('@/pwa/register')
    setupPWA()

    options.onNeedRefresh?.()
    await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalledTimes(1))
    const { onDismiss } = mocks.toast.mock.calls[0][1] as { onDismiss: () => void }
    onDismiss()

    options.onNeedRefresh?.()
    await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalledTimes(2))
  })

  it('does not reopen the prompt while the page is reloading', async () => {
    const updateSW = vi.fn().mockResolvedValue(undefined)
    let options: RegisterOptions = {}
    mocks.registerSW.mockImplementation((opts: RegisterOptions) => {
      options = opts
      return updateSW
    })
    const { setupPWA } = await import('@/pwa/register')
    setupPWA()

    options.onNeedRefresh?.()
    await vi.waitFor(() => expect(mocks.toast).toHaveBeenCalledTimes(1))
    const toastOptions = mocks.toast.mock.calls[0][1] as {
      onDismiss: () => void
      action: { onClick: () => void }
    }
    toastOptions.action.onClick()
    toastOptions.onDismiss()

    options.onNeedRefresh?.()
    await settle()
    expect(mocks.toast).toHaveBeenCalledTimes(1)
  })

  it('dismisses the toast when Reload is clicked', async () => {
    const updateSW = vi.fn().mockResolvedValue(undefined)
    const onClick = await clickableUpdateAction(updateSW)

    onClick()

    expect(mocks.toast.dismiss).toHaveBeenCalledWith('toast-id')
  })
})

describe('getSWRegistration', () => {
  const useServiceWorker = (registration: unknown) => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: {
        ready: new Promise(() => {}),
        getRegistration: vi.fn().mockResolvedValue(registration),
      },
      configurable: true,
    })
  }

  beforeEach(() => {
    vi.resetModules()
    vi.useFakeTimers()
    Object.defineProperty(window, 'location', { value: { pathname: '/' }, configurable: true, writable: true })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('waits out a slow first install instead of giving up at the timeout', async () => {
    const installing = fakeWorker('installing')
    const registration = { installing, waiting: null }
    useServiceWorker(registration)
    const { getSWRegistration } = await import('@/pwa/register')

    let result: unknown = 'pending'
    getSWRegistration().then((value) => { result = value })
    await vi.advanceTimersByTimeAsync(8000)
    expect(result).toBe('pending')

    installing.become('activated')
    await vi.advanceTimersByTimeAsync(0)
    expect(result).toBe(registration)
  })

  it('gives up when the installing worker is thrown away', async () => {
    const installing = fakeWorker('installing')
    useServiceWorker({ installing, waiting: null })
    const { getSWRegistration } = await import('@/pwa/register')

    const result = getSWRegistration()
    await vi.advanceTimersByTimeAsync(8000)
    installing.become('redundant')

    expect(await result).toBeUndefined()
  })

  it('gives up at the timeout when no worker is on its way (vite dev)', async () => {
    useServiceWorker(undefined)
    const { getSWRegistration } = await import('@/pwa/register')

    const result = getSWRegistration()
    await vi.advanceTimersByTimeAsync(8000)

    expect(await result).toBeUndefined()
  })
})
