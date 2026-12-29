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

/**
 * The language the widget speaks. English is built in; any other comes as a pack
 * of words with the widget's start-up data (`language`), and only the one the
 * widget uses. A pack covers the panel, the server's fixed texts (server-text.ts),
 * the embed loader's labels and the dashboard preview's sample; the chat UI layer
 * takes its own share (ui-layer `languages`, registered here as it loads). Anything a pack leaves out stays
 * English. The AI's replies follow the visitor on their own.
 */

import { reactive } from 'vue'
import { applyPanelCopy, applyPreviewSampleCopy, PANEL_COPY } from './copy'
import type { CopyOverrides } from './copy-format'
import { ENGLISH_SERVER_TEXT, matchServerText, type ServerTextCopy } from './server-text'
import { ENGLISH_LOADER_COPY, pickLoaderCopy } from './loader/loaderCopy.js'

export type TextDirection = 'ltr' | 'rtl'

/** What the server sends for a language other than English. */
export interface WidgetLanguagePack {
    /** The language the business picked or the visitor's browser asked for, e.g. "fr". */
    code: string
    /** BCP 47 tag for lang= and Intl formats, e.g. "fr", "zh-CN". */
    locale: string
    dir: TextDirection
    copy: {
        panel?: CopyOverrides
        presence?: CopyOverrides
        server?: CopyOverrides
        loader?: CopyOverrides
        preview?: CopyOverrides
        layer?: CopyOverrides
    }
}

/** A chat UI layer's part in it (ui-layer/types.ts). */
export interface WidgetLanguageHook {
    /** The layer's own words in the pack's language (null: English). */
    apply?(layer: CopyOverrides | null, locale: string): void
}

export const ENGLISH = 'en'

/** The language now shown: lang= and dir= on the panel, and the locale for dates and prices. */
export const widgetLanguage = reactive({ code: ENGLISH, locale: ENGLISH, dir: 'ltr' as TextDirection })

let serverWords: ServerTextCopy | null = null
let layerHook: WidgetLanguageHook | null = null
let layerWords: { words: CopyOverrides | null; locale: string } = { words: null, locale: ENGLISH }
let loaderWords: Record<string, string> = { ...ENGLISH_LOADER_COPY }

const isObject = (value: unknown): value is Record<string, unknown> =>
    !!value && typeof value === 'object' && !Array.isArray(value)

const section = (value: unknown): CopyOverrides | null => (isObject(value) ? value : null)

function validLocale(locale: unknown): string | null {
    if (typeof locale !== 'string' || !locale) return null
    try {
        return Intl.getCanonicalLocales(locale)[0] ?? null
    } catch {
        return null
    }
}

/** The pack when it is one (a bad one is no pack: the widget stays English). */
export function readPack(value: unknown): WidgetLanguagePack | null {
    if (!isObject(value) || typeof value.code !== 'string' || !isObject(value.copy)) return null
    const locale = validLocale(value.locale)
    if (!locale || locale.toLowerCase().startsWith(ENGLISH)) return null
    return { code: value.code, locale, dir: value.dir === 'rtl' ? 'rtl' : 'ltr', copy: value.copy }
}

function serverCopy(value: CopyOverrides | null): ServerTextCopy | null {
    if (!value) return null
    const words = { ...ENGLISH_SERVER_TEXT } as ServerTextCopy
    for (const key of Object.keys(words) as (keyof ServerTextCopy)[]) {
        const text = value[key]
        if (typeof text === 'string' && text.trim()) words[key] = text
    }
    return words
}

function tellLayer(): void {
    try {
        layerHook?.apply?.(layerWords.words, layerWords.locale)
    } catch (error) {
        console.error('Chat UI layer could not change language', error)
    }
}

/** The chat UI layer's hook (ui-layer/index.ts), told the language now shown and each change. */
export function registerLayerLanguage(hook: WidgetLanguageHook | undefined): void {
    layerHook = hook ?? null
    tellLayer()
}

/** Shows the widget in the pack's language; null or a bad pack is English. */
export function applyWidgetLanguage(value?: unknown): void {
    const pack = readPack(value)
    const locale = pack?.locale ?? ENGLISH
    const copy = pack?.copy ?? {}
    applyPanelCopy(section(copy.panel), section(copy.presence), locale)
    applyPreviewSampleCopy(section(copy.preview))
    serverWords = serverCopy(section(copy.server))
    loaderWords = pickLoaderCopy(section(copy.loader))
    layerWords = { words: section(copy.layer), locale }
    tellLayer()
    Object.assign(widgetLanguage, { code: pack?.code ?? ENGLISH, locale, dir: pack?.dir ?? 'ltr' })
}

/** One of the server's fixed texts in the widget's language; anything else as it came. */
export function serverText(text: string): string
export function serverText(text: string | null | undefined): string | null | undefined
export function serverText(text: string | null | undefined): string | null | undefined {
    if (!text || !serverWords) return text
    return matchServerText(text, serverWords) ?? text
}

/** A server error banner in the widget's language. One it doesn't know reads as the
 * generic error, since its English detail would mean nothing to the visitor. */
export function serverError(text: string): string {
    if (!serverWords) return text
    return matchServerText(text, serverWords) ?? PANEL_COPY.genericError
}

/** The embed loader's words, sent with the widget's look (CUSTOMIZATION_UPDATE). */
export const loaderCopy = (): Record<string, string> => ({ ...loaderWords })

/** The locale for dates and numbers: the widget's language, else the browser's. */
export const formatLocale = (): string | undefined =>
    (widgetLanguage.code === ENGLISH ? undefined : widgetLanguage.locale)

/** The browser's preferred languages, at most five, most preferred first. */
export const browserLanguages = (nav: Pick<Navigator, 'languages' | 'language'> = navigator): string[] =>
    (nav.languages?.length ? [...nav.languages] : [nav.language]).filter(Boolean).slice(0, 5)

/** The languages status cards are written in: the widget's own first, when it has one. */
export const cardLanguages = (nav: Pick<Navigator, 'languages' | 'language'> = navigator): string[] => {
    const own = formatLocale()
    return (own ? [own, ...browserLanguages(nav)] : browserLanguages(nav)).slice(0, 5)
}
