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
 * The steps of a one-click connect (utils/metaSignupSteps), with the one it is
 * on marked when that's known. Colours come from the page around it, so the
 * dashboard and the Shopify app can both show it.
 */
defineProps<{
  steps: string[]
  /** The step under way, counted from 0; null when it can't be told */
  current: number | null
}>()
</script>

<template>
  <ol class="signup-steps" aria-label="What to do in Meta's window">
    <li
      v-for="(text, index) in steps"
      :key="index"
      :class="{ done: current !== null && index < current, current: index === current }"
      :aria-current="index === current ? 'step' : undefined"
    >
      <span class="signup-steps__number" aria-hidden="true">{{ index + 1 }}</span>
      <span>{{ text }}</span>
    </li>
  </ol>
</template>

<style scoped>
.signup-steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  text-align: left;
}
.signup-steps li {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  gap: 8px;
  align-items: start;
}
.signup-steps__number {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1px solid var(--border-color, currentColor);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
}
.signup-steps li.done {
  opacity: 0.6;
}
.signup-steps li.current {
  font-weight: 600;
}
.signup-steps li.current .signup-steps__number {
  background: var(--accent-solid, currentColor);
  border-color: transparent;
  color: var(--on-accent-solid, #fff);
}
</style>
