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
 * The reply box's help center button: opens the details panel at its help
 * center section, to find an article and read it before anything goes into the
 * reply. Shown only in the inbox, and only when the help center has published
 * articles.
 */
import { navIconSvg } from '@/components/layout/navIcons'
import { useHelpCenterArticlesAvailable } from '@/composables/useHelpCenterArticlesAvailable'
import { useInboxHelpCenter } from './inboxHelpCenter'

const helpCenter = useInboxHelpCenter()
const { available } = useHelpCenterArticlesAvailable()
</script>

<template>
  <button
    v-if="helpCenter && available"
    type="button"
    class="tool"
    aria-label="Find a help center article"
    aria-controls="inbox-details"
    title="Find a help center article"
    @click="helpCenter.open()"
  >
    <span aria-hidden="true" v-html="navIconSvg('helpcenter', 16)"></span>
  </button>
</template>
