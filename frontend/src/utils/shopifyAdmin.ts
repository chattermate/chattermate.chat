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

import { getSHOPIFY_API_KEY } from '@/config/api'

/** The domain ends up in a link, so it has to be a store's own address. */
const SHOP_DOMAIN = /^[a-z0-9][a-z0-9-]*\.myshopify\.com$/i
const SHOPIFY_ADMIN = 'https://admin.shopify.com'

/** Our app inside the store's Shopify admin. Shopify finds an app by its API
 *  key; an install without one gets the store's list of apps. */
export function shopifyAppUrl(shopDomain: string): string {
  if (!SHOP_DOMAIN.test(shopDomain)) return SHOPIFY_ADMIN
  const apps = `https://${shopDomain}/admin/apps`
  const apiKey = getSHOPIFY_API_KEY()
  return apiKey ? `${apps}/${encodeURIComponent(apiKey)}` : apps
}
