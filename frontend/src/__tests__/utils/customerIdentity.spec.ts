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
import { customerName } from '@/components/inbox/inboxPresentation'
import { externalIdName, personName } from '@/utils/customerIdentity'

describe('someone known only by their id', () => {
  it('is called by it in the inbox and in People', () => {
    expect(customerName({ external_id: '42' })).toBe('Customer 42')
    expect(personName({ external_id: '42', is_anonymous: false })).toBe('Customer 42')
  })

  it('goes by a name or an email when there is one', () => {
    expect(customerName({ external_id: '42', full_name: 'Mei Chen' })).toBe('Mei Chen')
    expect(personName({ external_id: '42', email: 'mei@example.com', is_anonymous: false })).toBe('mei@example.com')
  })
})

describe('someone with no id', () => {
  it('keeps the names used before', () => {
    expect(externalIdName(null)).toBe('')
    expect(customerName({})).toBe('Visitor')
    expect(personName({ is_anonymous: true })).toBe('Anonymous visitor')
    expect(personName({ is_anonymous: false })).toBe('—')
  })
})
