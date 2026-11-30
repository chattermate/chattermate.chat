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
 * The Ask AI palette's tappable choices, one per row: the welcome suggestions, an
 * answer's follow-ups and a page step's replies all look and behave the same.
 */
defineProps<{
    choices: string[]
    /** Shown above the rows ("Suggested"); without it the group is named by ariaLabel. */
    label?: string
    ariaLabel?: string
    disabled?: boolean
}>()
const emit = defineEmits<{ (e: 'pick', choice: string, index: number): void }>()
</script>

<template>
    <div class="askai-choices" role="group" :aria-label="ariaLabel || label">
        <p v-if="label" class="askai-choices__label">{{ label }}</p>
        <button
            v-for="(choice, index) in choices"
            :key="choice"
            type="button"
            class="askai-choices__choice"
            :disabled="disabled"
            @click="emit('pick', choice, index)"
        >
            <span>{{ choice }}</span>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
        </button>
    </div>
</template>

<style scoped>
.askai-choices { display: flex; flex-direction: column; gap: 6px; }

.askai-choices__label {
    display: block;
    margin: 0 0 2px;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--cm-muted);
}

.askai-choices__choice {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    width: 100%;
    text-align: left;
    padding: 11px 13px;
    border: 1px solid var(--cm-border);
    border-radius: 10px;
    background: var(--cm-agent-bg);
    color: var(--cm-text);
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: border-color 0.15s ease, transform 0.15s ease;
}

.askai-choices__choice:hover:not(:disabled) {
    border-color: var(--cm-accent-ink, var(--cm-accent));
    transform: translateX(2px);
}

.askai-choices__choice:disabled { opacity: 0.55; cursor: default; }
.askai-choices__choice svg { color: var(--cm-muted); flex-shrink: 0; }

@media (prefers-reduced-motion: reduce) {
    .askai-choices__choice:hover:not(:disabled) { transform: none; }
}
</style>
