<!--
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
-->

<script setup lang="ts">
import { computed } from 'vue'
import { channelGlyph } from '@/utils/channelGlyphs'
import { shopifyAppUrl } from '@/utils/shopifyAdmin'

/** Over the chat's settings: where the chat goes. A connected Shopify store is
 *  set up in the Shopify app; any other site needs the install code first. */
const props = defineProps<{
  /** The Shopify store this agent serves, if any */
  shopDomain?: string
}>()
defineEmits<{ (e: 'open-install'): void }>()

const INSTALL_ICON = 'M8 7l-5 5 5 5M16 7l5 5-5 5'
const icon = computed(() => (props.shopDomain ? channelGlyph('shopify').path : INSTALL_ICON))
</script>

<template>
  <div class="placement-notice">
    <span class="placement-notice__icon" aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path :d="icon" /></svg>
    </span>
    <template v-if="shopDomain">
      <p class="placement-notice__text">
        <strong>Connected to Shopify</strong>
        Choose products and placement for {{ shopDomain }} in the Shopify app.
      </p>
      <a class="placement-notice__action" :href="shopifyAppUrl(shopDomain)" target="_blank" rel="noopener">Open in Shopify</a>
    </template>
    <template v-else>
      <p class="placement-notice__text">Changes here show on your site once the chat is installed.</p>
      <button type="button" class="placement-notice__action" @click="$emit('open-install')">Get the install code</button>
    </template>
  </div>
</template>

<style scoped>
.placement-notice {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  background: var(--o04);
  border: 1px solid var(--o08);
  border-radius: 11px;
}

.placement-notice__icon {
  flex: none;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: var(--accent-bg-12);
  color: var(--accent-ink);
}

.placement-notice__text {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  color: var(--text2);
  font-size: 13.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.placement-notice__text strong {
  display: block;
  color: var(--text);
  font-weight: 600;
}

.placement-notice__action {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 0 13px;
  border: 1px solid var(--o14);
  border-radius: 9px;
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}

.placement-notice__action:hover {
  border-color: var(--accent-ink);
}

.placement-notice__action:focus-visible {
  outline: 2px solid var(--accent-ink);
  outline-offset: 2px;
}

/* On a phone the button goes under the text, full width */
@media (max-width: 560px) {
  .placement-notice {
    flex-wrap: wrap;
  }

  .placement-notice__text {
    flex-basis: calc(100% - 44px);
  }

  .placement-notice__action {
    flex: 1 1 100%;
    min-height: 44px;
  }
}
</style>
