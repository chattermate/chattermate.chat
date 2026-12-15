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

vi.mock('vue-sonner', () => ({ toast: { error: vi.fn() } }))
vi.mock('@/services/faq', () => ({
  faqService: { getOpenLink: vi.fn() },
}))

import { openHelpCenter } from '@/components/faq/openHelpCenter'
import { faqService } from '@/services/faq'
import type { HelpCenterSettings } from '@/types/faq'

const settings = (access: 'public' | 'private') => ({ private: access === 'private' }) as HelpCenterSettings

function click(type: 'click' | 'auxclick', button = 0) {
  return new MouseEvent(type, { button, cancelable: true })
}

describe('openHelpCenter', () => {
  beforeEach(() => {
    vi.mocked(faqService.getOpenLink).mockResolvedValue('https://hc.example/access/jwt?token=t')
  })
  afterEach(() => vi.restoreAllMocks())

  it('leaves links to a public help center alone', () => {
    const event = click('click')
    openHelpCenter(event, settings('public'))
    expect(event.defaultPrevented).toBe(false)
  })

  it.each([
    ['click', 0],
    ['auxclick', 1],
  ] as const)('opens a sign-in link on %s for a private site', async (type, button) => {
    const tab = { opener: {}, location: { href: '' } } as unknown as Window
    vi.spyOn(window, 'open').mockReturnValue(tab)
    const event = click(type, button)
    openHelpCenter(event, settings('private'))
    expect(event.defaultPrevented).toBe(true)
    expect(tab.opener).toBeNull()
    await vi.waitFor(() => expect(tab.location.href).toBe('https://hc.example/access/jwt?token=t'))
    expect(faqService.getOpenLink).toHaveBeenCalled()
  })

  it('stays on the dashboard when the browser blocks the new tab', async () => {
    vi.spyOn(window, 'open').mockReturnValue(null)
    const { toast } = await import('vue-sonner')
    vi.mocked(toast.error).mockClear()
    vi.mocked(faqService.getOpenLink).mockClear()
    const href = window.location.href
    const event = click('click')
    openHelpCenter(event, settings('private'))
    expect(event.defaultPrevented).toBe(true)
    expect(toast.error).toHaveBeenCalled()
    expect(faqService.getOpenLink).not.toHaveBeenCalled()
    expect(window.location.href).toBe(href)
  })

  it('ignores a right-click', () => {
    const open = vi.spyOn(window, 'open')
    const event = click('auxclick', 2)
    openHelpCenter(event, settings('private'))
    expect(event.defaultPrevented).toBe(false)
    expect(open).not.toHaveBeenCalled()
  })
})
