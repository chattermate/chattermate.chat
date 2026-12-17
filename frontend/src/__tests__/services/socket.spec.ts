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

import { beforeEach, describe, expect, it, vi } from 'vitest'

const io = vi.hoisted(() => vi.fn())
vi.mock('socket.io-client', () => ({ io }))
vi.mock('@/config/api', () => ({ getWsUrl: () => 'ws://test' }))

import { socketService } from '@/services/socket'

const fakeSocket = (state: { connected: boolean; active: boolean }) => ({
  ...state,
  on: vi.fn(),
  emit: vi.fn(),
  connect: vi.fn(),
  disconnect: vi.fn(),
})

describe('socketService.connect', () => {
  beforeEach(() => {
    socketService.disconnect()
    io.mockReset()
  })

  it('keeps a socket that is still reconnecting, with what it holds (#614)', () => {
    const reconnecting = fakeSocket({ connected: false, active: true })
    io.mockReturnValue(reconnecting)
    socketService.connect()

    socketService.connect()

    expect(io).toHaveBeenCalledOnce()
    expect(reconnecting.connect).not.toHaveBeenCalled()
  })

  it('tries again on a socket the server turned away', () => {
    const refused = fakeSocket({ connected: false, active: false })
    io.mockReturnValue(refused)
    socketService.connect()

    socketService.connect()

    expect(io).toHaveBeenCalledOnce()
    expect(refused.connect).toHaveBeenCalledOnce()
  })

  it('leaves a connected socket alone', () => {
    const live = fakeSocket({ connected: true, active: true })
    io.mockReturnValue(live)
    socketService.connect()

    socketService.connect()

    expect(io).toHaveBeenCalledOnce()
    expect(live.connect).not.toHaveBeenCalled()
  })

  it('makes a new socket after a disconnect', () => {
    io.mockReturnValue(fakeSocket({ connected: true, active: true }))
    socketService.connect()
    socketService.disconnect()

    socketService.connect()

    expect(io).toHaveBeenCalledTimes(2)
  })
})
