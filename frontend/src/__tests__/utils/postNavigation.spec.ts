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

import { afterEach, describe, expect, it, vi } from 'vitest'
import { navigateWithPost } from '@/utils/postNavigation'

describe('navigateWithPost', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  it('posts the fields to the URL in hidden inputs, not in the address', () => {
    const submitted: HTMLFormElement[] = []
    vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(function (this: HTMLFormElement) {
      submitted.push(this)
    })

    navigateWithPost('http://api.test/api/v1/sso/microsoft/start?connection=c1', { login_hint: 'ana@acme.example' })

    expect(submitted).toHaveLength(1)
    const [form] = submitted
    expect(form.method).toBe('post')
    expect(form.action).toBe('http://api.test/api/v1/sso/microsoft/start?connection=c1')
    expect(form.hidden).toBe(true)
    expect(form.isConnected).toBe(true)
    const inputs = [...form.querySelectorAll('input')]
    expect(inputs.map((i) => [i.type, i.name, i.value])).toEqual([['hidden', 'login_hint', 'ana@acme.example']])
  })
})
