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
 * The widget's words are data, so a language pack can be plain JSON from the
 * server: a text with `{name}` slots becomes a function taking the values in the
 * order the English text names them, and a plural (`{one, other, …}`) one taking
 * the count first (Intl.PluralRules picks the form for the language). A pack's
 * text may put the slots in any order; slots it leaves out stay out.
 */

export interface PluralText {
    one: string
    other: string
    zero?: string
    two?: string
    few?: string
    many?: string
}

/** One entry of a catalogue. */
export type CopyValue = string | PluralText | readonly string[] | Readonly<Record<string, string>>
export type CopyText = Readonly<Record<string, CopyValue>>

type Arg = string | number
type HasSlot<S extends string> = S extends `${string}{${string}}${string}` ? true : false

/** A catalogue as the widget reads it: slotted texts and plurals are functions. */
export type Compiled<T extends CopyText> = {
    [K in keyof T]: T[K] extends string
        ? HasSlot<T[K]> extends true ? (...args: Arg[]) => string : string
        : T[K] extends PluralText
            ? (count: number, ...args: Arg[]) => string
            : T[K] extends readonly string[] ? readonly string[] : Readonly<Record<string, string>>
}

/** A language's words for a catalogue: any subset, English for the rest. */
export type CopyOverrides = Record<string, unknown>

const SLOT = /\{(\w+)\}/g
const MAX_TEXT = 600
const PLURAL_FORMS = ['zero', 'one', 'two', 'few', 'many', 'other'] as const

export const slotNames = (text: string): string[] => [...text.matchAll(SLOT)].map(m => m[1])

/** `template` with each `{name}` replaced by its value; unknown slots stay as written. */
export function fill(template: string, values: Record<string, Arg>): string {
    return template.replace(SLOT, (whole, name: string) => (name in values ? String(values[name]) : whole))
}

const isPlural = (value: unknown): value is PluralText =>
    !!value && typeof value === 'object' && !Array.isArray(value)
    && typeof (value as PluralText).one === 'string' && typeof (value as PluralText).other === 'string'

const isText = (value: unknown): value is string =>
    typeof value === 'string' && value.length > 0 && value.length <= MAX_TEXT

const isTextList = (value: unknown, length: number): value is string[] =>
    Array.isArray(value) && value.length === length && value.every(isText)

const isTextMap = (value: unknown): value is Record<string, string> =>
    !!value && typeof value === 'object' && !Array.isArray(value) && Object.values(value).every(isText)

/** The pack's value when it has the English one's shape, else English. */
function chosen(english: CopyValue, override: unknown): CopyValue {
    if (typeof english === 'string') return isText(override) ? override : english
    if (Array.isArray(english)) return isTextList(override, english.length) ? override : english
    if (isPlural(english)) {
        if (!isPlural(override)) return english
        const forms: PluralText = { one: override.one, other: override.other }
        for (const form of PLURAL_FORMS) {
            const text = (override as unknown as Record<string, unknown>)[form]
            if (isText(text)) forms[form] = text
        }
        return forms
    }
    return isTextMap(override) ? { ...english, ...override } : english
}

function namedValues(names: string[], args: Arg[]): Record<string, Arg> {
    return Object.fromEntries(names.map((name, i) => [name, args[i] ?? '']))
}

function compileValue(english: CopyValue, value: CopyValue, locale: string): unknown {
    if (typeof english === 'string') {
        const names = slotNames(english)
        return names.length ? (...args: Arg[]) => fill(value as string, namedValues(names, args)) : value
    }
    if (isPlural(english)) {
        const forms = value as PluralText
        const names = slotNames(english.other)
        const rules = new Intl.PluralRules(locale)
        return (count: number, ...rest: Arg[]) => {
            const form = (forms as unknown as Record<string, string | undefined>)[rules.select(count)] ?? forms.other
            return fill(form, { ...namedValues(names, [count, ...rest]), n: count })
        }
    }
    return value
}

/** The catalogue in `overrides`' words where it has them, English elsewhere. */
export function compileCopy<T extends CopyText>(english: T, overrides?: CopyOverrides | null, locale = 'en'): Compiled<T> {
    const out: Record<string, unknown> = {}
    for (const key of Object.keys(english)) {
        const base = english[key]
        out[key] = compileValue(base, chosen(base, overrides?.[key]), locale)
    }
    return out as Compiled<T>
}
