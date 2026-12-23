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
*/
-->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import DashboardLayout from '@/layouts/DashboardLayout.vue'
import { CUSTOMIZATION_TAB } from '@/composables/useFaqWorkspace'
import { canAccessPath } from '@/router/routePermissions'
import { helpCenterReaderService } from '@/services/helpCenterReader'

// Kept alive while an article is open, so going back finds the search as it was
const KEPT_ALIVE = ['ReaderHome']
// Editors get the way to the editor; everyone else only reads
const canEdit = canAccessPath('/faq')
const siteUrl = ref<string | null>(null)
const customizeLink = { path: '/faq', query: { tab: CUSTOMIZATION_TAB } }

onMounted(async () => {
  try {
    siteUrl.value = await helpCenterReaderService.getSiteUrl()
  } catch {
    // The link to the public site is extra: the page works without it
    siteUrl.value = null
  }
})
</script>

<template>
  <DashboardLayout>
    <div class="reader-view">
      <div class="page-header">
        <div>
          <h1 class="page-header__title">Help center</h1>
          <p class="page-header__subtitle">Your team's articles, whether or not the help center is public.</p>
        </div>
        <div class="page-header__actions">
          <a v-if="siteUrl" class="page-header__link" :href="siteUrl" target="_blank" rel="noopener">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" /><path d="M15 3h6v6" /><path d="M10 14 21 3" /></svg>
            Public site
          </a>
          <RouterLink v-if="canEdit" class="page-header__link" :to="customizeLink">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 21v-7" /><path d="M4 10V3" /><path d="M12 21v-9" /><path d="M12 8V3" /><path d="M20 21v-5" /><path d="M20 12V3" /><path d="M1 14h6" /><path d="M9 8h6" /><path d="M17 16h6" /></svg>
            Customize
          </RouterLink>
          <RouterLink v-if="canEdit" class="page-header__link" to="/faq">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" /></svg>
            Edit articles
          </RouterLink>
        </div>
      </div>

      <RouterView v-slot="{ Component }">
        <KeepAlive :include="KEPT_ALIVE">
          <component :is="Component" />
        </KeepAlive>
      </RouterView>
    </div>
  </DashboardLayout>
</template>

<style scoped>
.reader-view {
  max-width: 1080px;
  margin: 0 auto;
  padding: 32px 24px 60px;
}

.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 28px;
  flex-wrap: wrap;
}

.page-header__title {
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 30px;
  letter-spacing: -0.02em;
  color: var(--text);
  margin: 0 0 8px;
}

.page-header__subtitle {
  font-size: 15px;
  color: var(--muted);
  margin: 0;
  max-width: 520px;
  line-height: 1.55;
}

.page-header__actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.page-header__link {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 15px;
  background: var(--o05);
  border: 1px solid var(--o14);
  border-radius: 11px;
  color: var(--text2);
  text-decoration: none;
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}

.page-header__link:hover {
  background: var(--o08);
}

@media (max-width: 640px) {
  .reader-view {
    padding: 20px 16px 48px;
  }

  .page-header__title {
    font-size: 24px;
  }
}
</style>
