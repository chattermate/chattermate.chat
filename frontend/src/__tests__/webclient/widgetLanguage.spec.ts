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

import { afterEach, describe, expect, it, vi } from 'vitest'
import { compileCopy, fill } from '@/webclient/copy-format'
import { ENGLISH_PANEL_COPY, PANEL_COPY, PANEL_PRESENCE_TEXT, PREVIEW_SAMPLE_COPY } from '@/webclient/copy'
import { ENGLISH_SERVER_TEXT, matchServerText, type ServerTextCopy } from '@/webclient/server-text'
import {
    applyWidgetLanguage, formatLocale, loaderCopy, readPack, registerLayerLanguage, serverError, serverText, widgetLanguage,
} from '@/webclient/widget-language'
import { ENGLISH_LOADER_COPY, pickLoaderCopy, withHost } from '@/webclient/loader/loaderCopy.js'
import { relativeTime } from '@/webclient/panel/history-groups'
import { describeOutcome } from '@/webclient/actions/receipts'
import { validateFormField } from '@/webclient/forms/validation'
import { cardLanguages } from '@/composables/useWidgetSocket'

const french = (copy: Record<string, unknown> = {}) => ({
    code: 'fr',
    locale: 'fr',
    dir: 'ltr',
    copy: {
        panel: {
            send: 'Envoyer le message',
            joined: '{name} a rejoint la conversation',
            historyCount: { one: '{n} conversation', other: '{n} conversations' },
            receiptDone: '{label} : fait',
            fieldRequired: '{label} est obligatoire',
            agoMinutes: 'il y a {n} min',
            poweredBy: 'Propulsé par',
        },
        presence: { ai: 'Répond instantanément' },
        server: { offline: 'Nous sommes absents.', contactThanksAt: 'Merci — un collègue vous écrira à {email}.', formEmail: 'E-mail' },
        loader: { openChat: 'Ouvrir le chat' },
        preview: { question: 'Les retours sont-ils gratuits ?', sourceNames: ['Politique de retour'] },
        ...copy,
    },
})

afterEach(() => applyWidgetLanguage(null))

describe('compileCopy', () => {
    it('turns slotted texts into functions in the English order, whatever order the pack uses', () => {
        const english = { change: 'Change {label} from {before} to {after}' } as const
        const copy = compileCopy(english, { change: '{after} remplace {before} pour {label}' })
        expect(copy.change('Plan', 'Free', 'Pro')).toBe('Pro remplace Free pour Plan')
    })

    it('picks the plural form for the language', () => {
        const english = { count: { one: '1 chat', other: '{n} chats' } } as const
        const polish = compileCopy(english, { count: { one: '{n} czat', few: '{n} czaty', many: '{n} czatów', other: '{n} czatu' } }, 'pl')
        expect(polish.count(1)).toBe('1 czat')
        expect(polish.count(3)).toBe('3 czaty')
        expect(polish.count(5)).toBe('5 czatów')
        expect(compileCopy(english).count(2)).toBe('2 chats')
    })

    it('keeps English for a missing, empty, oversized or wrongly shaped value', () => {
        const english = { a: 'A', b: 'B {x}', c: ['x', 'y'], d: { one: '1', other: '{n}' } } as const
        const copy = compileCopy(english, { a: '', b: 42, c: ['only one'], d: 'not a plural' })
        expect(copy.a).toBe('A')
        expect(copy.b('1')).toBe('B 1')
        expect(copy.c).toEqual(['x', 'y'])
        expect(copy.d(4)).toBe('4')
        expect(compileCopy(english, { a: 'x'.repeat(601) }).a).toBe('A')
    })

    it('leaves a slot it has no value for as written', () => {
        expect(fill('Hi {name}, {other}', { name: 'Sam' })).toBe('Hi Sam, {other}')
    })
})

describe('matchServerText', () => {
    const pack = { ...ENGLISH_SERVER_TEXT, offline: 'Hors ligne.', contactThanksAt: 'Merci, à {email}.' } as ServerTextCopy

    it('finds a server text exactly, slots included', () => {
        expect(matchServerText(ENGLISH_SERVER_TEXT.offline, pack)).toBe('Hors ligne.')
        expect(matchServerText('Thanks — a teammate will follow up at sam@example.com.', pack)).toBe('Merci, à sam@example.com.')
    })

    it('does not touch a text that only contains one', () => {
        expect(matchServerText(`Note: ${ENGLISH_SERVER_TEXT.offline}`, pack)).toBeNull()
        expect(matchServerText('Something the agent wrote', pack)).toBeNull()
    })
})

describe('applyWidgetLanguage', () => {
    it('shows the pack\'s words, English for the rest, and back to English with none', () => {
        applyWidgetLanguage(french())
        expect(PANEL_COPY.send).toBe('Envoyer le message')
        expect(PANEL_COPY.joined('Priya')).toBe('Priya a rejoint la conversation')
        expect(PANEL_COPY.historyCount(1)).toBe('1 conversation')
        expect(PANEL_COPY.stop).toBe(ENGLISH_PANEL_COPY.stop)
        expect(PANEL_PRESENCE_TEXT.ai).toBe('Répond instantanément')
        expect(PANEL_PRESENCE_TEXT.human).toContain('Online')
        expect(PREVIEW_SAMPLE_COPY.question).toBe('Les retours sont-ils gratuits ?')
        expect(PREVIEW_SAMPLE_COPY.sources[0].name).toBe('Politique de retour')
        expect(widgetLanguage).toMatchObject({ code: 'fr', locale: 'fr', dir: 'ltr' })

        applyWidgetLanguage(null)
        expect(PANEL_COPY.send).toBe('Send message')
        expect(PANEL_PRESENCE_TEXT.ai).toBe('Replies instantly')
        expect(PREVIEW_SAMPLE_COPY.question).toBe('Do you offer free returns?')
        expect(widgetLanguage).toMatchObject({ code: 'en', dir: 'ltr' })
    })

    it('sets right to left for a pack that says so', () => {
        applyWidgetLanguage({ ...french(), code: 'ar', locale: 'ar', dir: 'rtl' })
        expect(widgetLanguage.dir).toBe('rtl')
        expect(formatLocale()).toBe('ar')
    })

    it('treats a bad pack as English', () => {
        for (const bad of [null, 'fr', { code: 'fr' }, { code: 'fr', locale: '!!', copy: {} }, { code: 'en', locale: 'en', copy: { panel: { send: 'x' } } }]) {
            expect(readPack(bad)).toBeNull()
            applyWidgetLanguage(bad)
            expect(PANEL_COPY.send).toBe('Send message')
            expect(formatLocale()).toBeUndefined()
        }
    })

    it('puts the server\'s fixed texts and errors in the language, and leaves other text alone', () => {
        expect(serverText(ENGLISH_SERVER_TEXT.offline)).toBe(ENGLISH_SERVER_TEXT.offline)
        expect(serverError('Failed to join room')).toBe('Failed to join room')

        applyWidgetLanguage(french())
        expect(serverText(ENGLISH_SERVER_TEXT.offline)).toBe('Nous sommes absents.')
        expect(serverText('Thanks — a teammate will follow up at a@b.co.')).toBe('Merci — un collègue vous écrira à a@b.co.')
        expect(serverText('Hello from Priya')).toBe('Hello from Priya')
        // Known but untranslated: still the English text
        expect(serverText(ENGLISH_SERVER_TEXT.dailyLimit)).toBe(ENGLISH_SERVER_TEXT.dailyLimit)
        expect(serverError('Failed to join room')).toBe(PANEL_COPY.genericError)
    })

    it('tells a chat UI layer the language now shown, and each change, even one that loads late', () => {
        const apply = vi.fn()
        applyWidgetLanguage(french({ layer: { checkout: 'Paiement' } }))
        registerLayerLanguage({ apply })
        expect(apply).toHaveBeenLastCalledWith({ checkout: 'Paiement' }, 'fr')
        applyWidgetLanguage(null)
        expect(apply).toHaveBeenLastCalledWith(null, 'en')
        registerLayerLanguage({ apply: () => { throw new Error('broken layer') } })
        vi.spyOn(console, 'error').mockImplementation(() => {})
        expect(() => applyWidgetLanguage(french())).not.toThrow()
        expect(PANEL_COPY.send).toBe('Envoyer le message')
        registerLayerLanguage(undefined)
    })

    it('gives the loader the pack\'s words and English for the rest', () => {
        applyWidgetLanguage(french())
        expect(loaderCopy()).toMatchObject({ openChat: 'Ouvrir le chat', closeChat: 'Close chat' })
    })

    it('reaches the strings drawn outside components', () => {
        applyWidgetLanguage(french())
        expect(relativeTime(new Date(Date.now() - 5 * 60000).toISOString())).toBe('il y a 5 min')
        expect(describeOutcome({ status: 'ok', label: 'Thème' } as never).text).toBe('Thème : fait')
        // The contact form's default label is translated, a merchant's own label is not
        expect(validateFormField({ label: 'Email', required: true }, '')).toBe('E-mail est obligatoire')
        expect(validateFormField({ label: 'Company', required: true }, '')).toBe('Company est obligatoire')
    })
})

describe('pickLoaderCopy', () => {
    it('keeps known short strings only', () => {
        const picked = pickLoaderCopy({ openChat: 'Ouvrir', evil: 'x', closeChat: 7, chat: 'x'.repeat(401) })
        expect(picked.openChat).toBe('Ouvrir')
        expect(picked.closeChat).toBe(ENGLISH_LOADER_COPY.closeChat)
        expect(picked.chat).toBe(ENGLISH_LOADER_COPY.chat)
        expect('evil' in picked).toBe(false)
        expect(pickLoaderCopy(['x'])).toEqual(ENGLISH_LOADER_COPY)
        expect(withHost('on “{host}”', 'shop.test')).toBe('on “shop.test”')
    })
})

describe('cardLanguages', () => {
    const nav = { languages: ['de-DE', 'en'], language: 'de-DE' }

    it('puts the widget\'s language before the browser\'s, so status cards match the widget', () => {
        expect(cardLanguages(nav)).toEqual(['de-DE', 'en'])
        applyWidgetLanguage(french())
        expect(cardLanguages(nav)).toEqual(['fr', 'de-DE', 'en'])
        expect(cardLanguages({ languages: ['a', 'b', 'c', 'd', 'e'], language: 'a' })).toHaveLength(5)
    })
})
