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

// A page that may have been away looks again as soon as it is in front.
import { describe, it, expect, vi, afterEach } from 'vitest'
import { onPageReturn } from '@/utils/pageReturn'

describe('onPageReturn', () => {
  afterEach(() => vi.restoreAllMocks())

  it.each([
    ['unfrozen', () => document.dispatchEvent(new Event('resume'))],
    ['shown', () => document.dispatchEvent(new Event('visibilitychange'))],
    ['restored from the back/forward cache', () => window.dispatchEvent(new Event('pageshow'))],
    ['focused', () => window.dispatchEvent(new Event('focus'))],
    ['back online', () => window.dispatchEvent(new Event('online'))],
  ])('when %s', (_, event) => {
    const back = vi.fn()
    const stop = onPageReturn(back)
    event()
    expect(back).toHaveBeenCalledTimes(1)
    stop()
    event()
    expect(back).toHaveBeenCalledTimes(1)
  })

  it('not while hidden', () => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const back = vi.fn()
    const stop = onPageReturn(back)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(back).not.toHaveBeenCalled()
    stop()
  })
})
