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

import { afterEach, describe, expect, it } from 'vitest'
import { shopifyAppUrl } from '@/utils/shopifyAdmin'

const setApiKey = (key: string) => { (window as any).APP_CONFIG = { VITE_SHOPIFY_API_KEY: key } }

describe('shopifyAppUrl', () => {
  const original = (window as any).APP_CONFIG
  afterEach(() => { (window as any).APP_CONFIG = original })

  it("opens the app in the store's admin", () => {
    setApiKey('key1')
    expect(shopifyAppUrl('snow-store.myshopify.com')).toBe('https://snow-store.myshopify.com/admin/apps/key1')
  })

  it.each(['', 'evil.example', 'evil.example/x.myshopify.com', 'a.myshopify.com.evil.example'])(
    'never links to "%s"', (domain) => {
      setApiKey('key1')
      expect(shopifyAppUrl(domain)).toBe('https://admin.shopify.com')
    })
})
