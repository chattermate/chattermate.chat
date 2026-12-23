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
 * dashboard and the Shopify app can both show it. `title` sets it in a card.
 */
defineProps<{
  steps: string[]
  /** The step under way, counted from 0; null when it can't be told */
  current: number | null
  /** A heading over them, in a card */
  title?: string
}>()
</script>

<template>
  <section class="signup-steps" :class="{ 'signup-steps--card': title }">
    <h4 v-if="title" class="signup-steps__title">{{ title }}</h4>
    <ol class="signup-steps__list" aria-label="What to do in Meta's window">
      <li
        v-for="(text, index) in steps"
        :key="index"
        :class="{ done: current !== null && index < current, current: index === current }"
        :aria-current="index === current ? 'step' : undefined"
      >
        <span class="signup-steps__number" aria-hidden="true">{{ current !== null && index < current ? '✓' : index + 1 }}</span>
        <span class="signup-steps__text">{{ text }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.signup-steps {
  text-align: left;
}
.signup-steps--card {
  padding: 14px 16px;
  border: 1px solid var(--border-color, currentColor);
  border-radius: var(--radius-card, 12px);
  background: var(--background-soft, transparent);
}
.signup-steps__title {
  margin: 0 0 10px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--muted, inherit);
}
.signup-steps__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
  line-height: 1.5;
}
.signup-steps__list li {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}
.signup-steps__number {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 1px solid var(--accent-border, currentColor);
  background: var(--accent-bg-08, transparent);
  color: var(--accent-ink, inherit);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 600;
}
.signup-steps__list li.done {
  color: var(--muted, inherit);
}
.signup-steps__list li.done .signup-steps__number {
  border-color: transparent;
  background: var(--success-bg, transparent);
  color: var(--success-color, inherit);
}
.signup-steps__list li.current .signup-steps__text {
  font-weight: 600;
}
.signup-steps__list li.current .signup-steps__number {
  background: var(--accent-solid, currentColor);
  border-color: transparent;
  color: var(--on-accent-solid, #fff);
  box-shadow: 0 0 0 4px var(--accent-bg-12, transparent);
}
</style>
