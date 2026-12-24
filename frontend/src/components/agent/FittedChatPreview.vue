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
 * The chat preview at the size its window has on the site, shrunk only when that
 * doesn't fit the room it has. Ask AI designs keep their own palette size, and
 * without a window the preview takes the room it is given.
 */
import { computed } from 'vue'
import AgentChatPreviewPanel from './AgentChatPreviewPanel.vue'
import { chatPreviewScale, type PreviewWindow } from '@/utils/chatPreviewFit'
import type { AgentCustomization } from '@/types/agent'

const ASK_AI_STYLES: AgentCustomization['chat_style'][] = ['ASK_ANYTHING', 'AURORA']

const props = defineProps<{
    customization: AgentCustomization
    agentName: string
    agentId: string
    orbSeed?: string
    previewWindow?: PreviewWindow | null
    /** The width of the space around the preview, once it is known. */
    room?: number | null
}>()

const panel = computed(() => ({
    customization: props.customization,
    agentName: props.agentName,
    agentId: props.agentId,
    orbSeed: props.orbSeed,
}))
const fit = computed(() => {
    if (!props.previewWindow || ASK_AI_STYLES.includes(props.customization.chat_style)) return null
    const { windowWidth, windowHeight } = props.previewWindow
    const scale = chatPreviewScale(props.previewWindow, props.room)
    return {
        window: { windowWidth, windowHeight },
        box: { width: `${Math.round(windowWidth * scale)}px`, height: `${Math.round(windowHeight * scale)}px` },
        inner: {
            // Its own width whatever the box's, or the panel narrows to the box and is then shrunk again
            width: `${windowWidth}px`,
            ...(scale < 1 && { transform: `scale(${scale})`, transformOrigin: 'top left' }),
        },
    }
})
</script>

<template>
    <div v-if="fit" class="chat-preview-fit" :style="fit.box">
        <div :style="fit.inner">
            <AgentChatPreviewPanel v-bind="{ ...panel, ...fit.window }" />
        </div>
    </div>
    <AgentChatPreviewPanel v-else v-bind="panel" />
</template>
