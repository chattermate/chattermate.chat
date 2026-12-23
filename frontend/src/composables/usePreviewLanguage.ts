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

import { onScopeDispose, watch, type Ref } from 'vue'
import type { AgentCustomization } from '../types/agent'
import { useEnterpriseFeatures } from './useEnterpriseFeatures'
import { applyWidgetLanguage, ENGLISH } from '../webclient/widget-language'

type PackLoader = (code: string) => Promise<unknown>

/** Fetches a language's pack for the preview; null without one (the open-source build). */
async function packLoader(): Promise<PackLoader | null> {
    const { hasEnterpriseModule, loadModule, moduleImports } = useEnterpriseFeatures()
    if (!hasEnterpriseModule) return null
    const module = await loadModule(moduleImports.widgetLanguagePacks)
    return module?.previewPack ?? null
}

/** The language a customization asks for (customization_metadata.language), if any. */
export const chosenLanguage = (customization: Partial<AgentCustomization>): string | null => {
    const code = customization.customization_metadata?.language
    return typeof code === 'string' && code && code !== ENGLISH ? code : null
}

/**
 * The dashboard preview in the language the business is choosing, saved or not.
 * An installed module fetches the pack (without one the preview stays English); a
 * slower answer for an earlier choice never wins. Leaving the preview puts the
 * page's own words back.
 */
export function usePreviewLanguage(customization: Readonly<Ref<Partial<AgentCustomization>>>): void {
    let asked = 0
    watch(() => chosenLanguage(customization.value), async (code) => {
        const request = ++asked
        if (!code) {
            applyWidgetLanguage(null)
            return
        }
        try {
            const load = await packLoader()
            const pack = load ? await load(code) : null
            if (request === asked) applyWidgetLanguage(pack)
        } catch {
            if (request === asked) applyWidgetLanguage(null)
        }
    }, { immediate: true })
    onScopeDispose(() => {
        asked++
        applyWidgetLanguage(null)
    })
}
