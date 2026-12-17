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
import { parseHelpCenterOpenTarget } from '@/utils/helpCenterOpen'

const HC = '6c534653-0000-4000-8000-000000000001'

describe('parseHelpCenterOpenTarget', () => {
  it('reads the help center and the page', () => {
    expect(parseHelpCenterOpenTarget({ hc: HC, return_to: '/a/x?q=1' })).toEqual({ helpCenterId: HC, returnTo: '/a/x?q=1' })
  })

  it('takes the first of repeated values', () => {
    expect(parseHelpCenterOpenTarget({ hc: [HC, 'x'], return_to: ['/a', '/b'] })).toEqual({ helpCenterId: HC, returnTo: '/a' })
  })

  it.each([undefined, '', 'nope', '../'])('needs a help center id (%s)', (hc) => {
    expect(parseHelpCenterOpenTarget({ hc, return_to: '/a' })).toBeNull()
  })

  it.each(['https://evil.example/', '//evil.example', 'a/b', '/\\evil.example', '', undefined])(
    'drops a return path that is not on the site (%s)',
    (returnTo) => {
      expect(parseHelpCenterOpenTarget({ hc: HC, return_to: returnTo })).toEqual({ helpCenterId: HC, returnTo: null })
    },
  )
})
