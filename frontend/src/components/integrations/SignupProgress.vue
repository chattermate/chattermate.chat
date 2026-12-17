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
/**
 * A one-click connect under way: what is happening now, the steps with the
 * one it is on, and the dialog's own way out in its slot (Back).
 */
import { computed } from 'vue'
import SignupSteps from '@/components/integrations/SignupSteps.vue'

const props = defineProps<{
  /** The channel's name, as people know it */
  label: string
  steps: string[]
  current: number | null
  /** Meta's window is done and ChatterMate is connecting it */
  finishing: boolean
}>()

const title = computed(() => (props.finishing ? `Connecting ${props.label}` : 'Waiting for Facebook'))
const detail = computed(() => (props.finishing
  ? 'This takes a few seconds.'
  : "Follow these steps in Facebook's window."))
</script>

<template>
  <section class="signup-progress" :aria-busy="true">
    <div class="signup-progress__head">
      <span class="signup-progress__icon" aria-hidden="true">
        <font-awesome-icon icon="fa-solid fa-spinner" spin />
      </span>
      <div role="status" aria-live="polite">
        <h4 class="signup-progress__title">{{ title }}</h4>
        <p class="signup-progress__detail">{{ detail }}</p>
      </div>
    </div>
    <SignupSteps :steps="steps" :current="current" title="What to do" />
    <slot />
  </section>
</template>

<style scoped>
.signup-progress {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.signup-progress__head {
  display: flex;
  align-items: center;
  gap: 12px;
}
.signup-progress__icon {
  flex: none;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--accent-bg-12);
  color: var(--accent-ink);
  font-size: 18px;
}
.signup-progress__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.signup-progress__detail {
  margin: 2px 0 0;
  font-size: 14px;
  color: var(--muted);
}
@media (prefers-reduced-motion: reduce) {
  .signup-progress__icon :deep(.fa-spin) {
    animation: none;
  }
}
</style>
