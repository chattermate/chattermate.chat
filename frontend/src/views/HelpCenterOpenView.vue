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
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import BrandMark from '@/components/common/BrandMark.vue'
import { faqService } from '@/services/faq'
import { parseHelpCenterOpenTarget } from '@/utils/helpCenterOpen'

// A help center open only to the org's own team sends signed-out visitors
// here. The router's sign-in comes first; this page then swaps the session for
// a one-time link back to the page they asked for.
const route = useRoute()
const target = computed(() => parseHelpCenterOpenTarget(route.query as Record<string, unknown>))
const error = ref('')
const opening = ref(false)

async function open() {
  if (!target.value) return
  opening.value = true
  error.value = ''
  try {
    // replace(): Back from the help center must not land on this page again
    window.location.replace(await faqService.getOpenLink(target.value))
  } catch (e) {
    error.value = (e as Error).message
    opening.value = false
  }
}

onMounted(open)
</script>

<template>
  <main class="hc-open">
    <section class="hc-open__card" aria-labelledby="hc-open-title">
      <BrandMark :size="40" />
      <template v-if="!target">
        <h1 id="hc-open-title">This link isn't complete</h1>
        <p class="hc-open__text">Open the help center's address again to sign in to it.</p>
        <router-link class="hc-open__button" to="/">Go to the dashboard</router-link>
      </template>
      <template v-else-if="error">
        <h1 id="hc-open-title">We couldn't open the help center</h1>
        <p class="hc-open__error" role="alert">{{ error }}</p>
        <div class="hc-open__actions">
          <button class="hc-open__button" type="button" @click="open">Try again</button>
          <router-link class="hc-open__link" to="/">Go to the dashboard</router-link>
        </div>
      </template>
      <template v-else>
        <h1 id="hc-open-title">Opening the help center…</h1>
        <p class="hc-open__text" role="status">{{ opening ? 'Signing you in to your team\'s help center.' : '' }}</p>
      </template>
    </section>
  </main>
</template>

<style scoped>
.hc-open {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-lg);
  background: var(--background-base);
  color: var(--text-primary);
  font-family: var(--font-sans);
  box-sizing: border-box;
}

.hc-open__card {
  width: 100%;
  max-width: 440px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-md);
  padding: var(--space-xl);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-card-lg);
  background: var(--surface);
  box-shadow: var(--shadow-md);
  box-sizing: border-box;
}

h1 {
  margin: 0;
  font-size: var(--text-xl);
  color: var(--text-heading);
}

.hc-open__text {
  margin: 0;
  color: var(--text-muted);
}

.hc-open__error {
  margin: 0;
  color: var(--error-color);
}

.hc-open__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-md);
}

.hc-open__button {
  padding: var(--space-sm) var(--space-lg);
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-color);
  color: var(--on-accent);
  font: inherit;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}

.hc-open__link {
  color: var(--accent-color);
  text-decoration: none;
}
</style>
