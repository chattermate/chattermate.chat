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
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, effectScope, h, nextTick, ref } from 'vue'
import type { VueWrapper } from '@vue/test-utils'
import type { WidgetUiLayer } from '@/webclient/ui-layer/types'

/**
 * A chat UI layer opening the chat itself (ui-layer, startScreen): what it replaces,
 * when it steps aside, the email it puts off, and what its messages are about.
 */

const layer = vi.hoisted(() => ({ current: {} as Record<string, any> }))
vi.mock('@/webclient/ui-layer/no-layer', () => ({ default: layer.current }))
vi.mock('@/composables/useWidgetSocket', async () => (await import('./widgetHarness')).socketModule())

import PanelWidget from '@/webclient/panel/PanelWidget.vue'
import { usePreviewController } from '@/composables/usePreviewController'
import { previewSampleConversation } from '@/webclient/panel/preview-sample'
import { fakeController, mountWithController, type FakeController } from './panelFakeController'
import { mountWidget, resetSocket, settle, socket, socketCalls } from './widgetHarness'

const Opening = defineComponent({ render: () => h('div', { class: 'test-opening' }, 'Pick one') })
const useLayer = (parts: WidgetUiLayer) => {
    Object.keys(layer.current).forEach(key => delete layer.current[key])
    Object.assign(layer.current, parts)
}

let wrapper: VueWrapper<any> | undefined
let ctrl: FakeController
const mountPanel = (overrides: Partial<FakeController> = {}) => {
    ctrl = fakeController(overrides)
    wrapper = mountWithController(PanelWidget, ctrl)
}

beforeEach(() => {
    resetSocket()
    useLayer({})
})
afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    document.body.innerHTML = ''
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
})

describe('the start screen', () => {
    it('stands in for the greeting and the suggestions, above the help center row', () => {
        useLayer({ startScreen: Opening, showsStartScreen: () => true })
        mountPanel({ quickActions: ref(['Track my order']), helpCenterUrl: ref('https://help.shop.example') })
        const start = wrapper!.get('.cm-start')
        expect(start.find('.test-opening').exists()).toBe(true)
        expect(start.find('.cm-start__greeting').exists()).toBe(false)
        expect(start.text()).not.toContain('Track my order')
        expect(start.html()).toContain('https://help.shop.example')
    })

    it('steps aside, and comes in, as the layer says', async () => {
        const shows = ref(false)
        useLayer({ startScreen: Opening, showsStartScreen: () => shows.value })
        mountPanel()
        expect(wrapper!.find('.test-opening').exists()).toBe(false)
        expect(wrapper!.find('.cm-start__greeting').exists()).toBe(true)
        shows.value = true
        await nextTick()
        expect(wrapper!.find('.test-opening').exists()).toBe(true)
    })

    it('keeps what was picked on it while the history is asked for, until there are messages', async () => {
        useLayer({ startScreen: Opening, showsStartScreen: () => true })
        mountPanel()
        const shown = wrapper!.get('.test-opening').element
        ctrl.awaitingHistory.value = true
        await nextTick()
        ctrl.awaitingHistory.value = false
        await nextTick()
        expect(wrapper!.get('.test-opening').element).toBe(shown)
        ctrl.awaitingHistory.value = true
        ctrl.messages.value = [{ message: 'Is it soft?', message_type: 'user', created_at: '', session_id: '' }]
        await nextTick()
        expect(wrapper!.find('.test-opening').exists()).toBe(false)
    })

    it('waits for a history already on its way', async () => {
        useLayer({ startScreen: Opening, showsStartScreen: () => true })
        mountPanel({ awaitingHistory: ref(true) })
        expect(wrapper!.find('.test-opening').exists()).toBe(false)
        ctrl.awaitingHistory.value = false
        await nextTick()
        expect(wrapper!.find('.test-opening').exists()).toBe(true)
    })

    it('leaves the panel its own start state when the layer fails', () => {
        const logged = vi.spyOn(console, 'error').mockImplementation(() => {})
        useLayer({ startScreen: Opening, showsStartScreen: () => { throw new Error('no products') } })
        mountPanel()
        expect(wrapper!.find('.cm-start__greeting').exists()).toBe(true)
        expect(logged).toHaveBeenCalled()
    })

    it('asks for the email with the first message, not before, and moves the visitor there', async () => {
        useLayer({ startScreen: Opening, showsStartScreen: () => true })
        mountPanel({ awaitingEmail: ref(true) })
        expect(wrapper!.find('.cm-email-card').exists()).toBe(false)

        // What useComposer does with a send while the email is missing
        ctrl.heldForEmail.value = true
        ctrl.emailGateError.value = 'Please enter your email address.'
        await nextTick()
        await nextTick()
        expect(wrapper!.find('.test-opening').exists()).toBe(true)
        const field = wrapper!.get('.cm-email-card input[type="email"]')
        expect(document.activeElement).toBe(field.element)
        expect(wrapper!.get('.cm-email-card [role="alert"]').text()).toBe('')
    })
})

describe('in the dashboard preview', () => {
    it('shows the start state while the layer opens the chat, else the sample', async () => {
        const shows = ref(false)
        useLayer({ startScreen: Opening, showsStartScreen: () => shows.value })
        const scope = effectScope()
        const preview = scope.run(() => usePreviewController(ref({}), previewSampleConversation(), {
            widgetId: ref('a-1'), agentName: ref('Ada'), photoUrl: ref(''), width: ref(400), height: ref(600),
        }))!
        expect(preview.messages.value.length).toBeGreaterThan(0)
        shows.value = true
        await nextTick()
        expect(preview.messages.value).toEqual([])
        shows.value = false
        await nextTick()
        expect(preview.messages.value.length).toBeGreaterThan(0)
        scope.stop()
    })
})

describe('the layer\'s tags', () => {
    const AboutTag = defineComponent({ props: ['about'], render() { return h('i', { class: 'test-about' }, this.about.handle) } })

    it("says in the visitor's own message what it is about", () => {
        useLayer({ aboutTag: AboutTag })
        const said = (attributes?: Record<string, any>) => ({ message: 'Is it soft?', message_type: 'user', created_at: '', session_id: '', attributes })
        mountPanel({ messages: ref([said({ about: { kind: 'product', handle: 'linen-shirt' } }), said()]) })
        expect(wrapper!.findAll('.cm-user').map(bubble => bubble.find('.test-about').exists())).toEqual([true, false])
        expect(wrapper!.get('.test-about').text()).toBe('linen-shirt')
    })

    it('goes in the message box before its text', () => {
        useLayer({ composerStart: Opening })
        mountPanel()
        expect(wrapper!.get('.cm-composer .test-opening').element.nextElementSibling?.tagName).toBe('TEXTAREA')
    })
})

describe('what a message is about', () => {
    const mountLive = async (parts: WidgetUiLayer, initialData = {}) => {
        useLayer(parts)
        wrapper = (await mountWidget({ initialData })).wrapper
        await settle(wrapper, 6)
        await wrapper!.get('textarea').setValue('Is it see-through?')
        await wrapper!.get('textarea').trigger('keydown', { key: 'Enter' })
        await settle(wrapper, 6)
        return socketCalls.sendMessage.mock.calls[0][3]
    }

    it('goes with the message, read as it is sent', async () => {
        const about = vi.fn(() => ({ kind: 'product', handle: 'linen-shirt' }) as const)
        expect(await mountLive({ messageAbout: about })).toEqual({ about: { kind: 'product', handle: 'linen-shirt' } })
        expect(about).toHaveBeenCalledTimes(1)
    })

    it('is left out once a person has the chat, who reads the conversation', async () => {
        socket.humanAgent.value = { human_agent_name: 'Sam' }
        expect(await mountLive({ messageAbout: () => ({ kind: 'product', handle: 'linen-shirt' }) })).toEqual({})
    })

    it('is left out when the layer has nothing to say, or fails', async () => {
        expect(await mountLive({ messageAbout: () => null })).toEqual({})
        wrapper!.unmount()
        resetSocket()
        vi.spyOn(console, 'error').mockImplementation(() => {})
        expect(await mountLive({ messageAbout: () => { throw new Error('x') } })).toEqual({})
    })

    it("starts the layer with the server's data, or an empty object", async () => {
        const setup = vi.fn()
        await mountLive({ setup }, { layer: { picks: ['linen-shirt'] } })
        expect(setup.mock.calls[0][0].pageData).toEqual({ picks: ['linen-shirt'] })
        wrapper!.unmount()
        resetSocket()
        await mountLive({ setup }, { layer: null })
        expect(setup.mock.calls[1][0].pageData).toEqual({})
    })
})

describe('on a phone that shows the opening as a sheet', () => {
    const PHONE = { expand: false, backdrop: false, navigate: true, swipe: true, contentHeight: true, sheet: true }
    const field = () => wrapper!.get('textarea')

    beforeEach(() => {
        vi.useFakeTimers()
        useLayer({ startScreen: Opening, showsStartScreen: () => true })
    })
    afterEach(() => { vi.useRealTimers() })

    it('leaves the keyboard down until the visitor taps the message box, then takes the screen', async () => {
        const post = vi.spyOn(window.parent, 'postMessage').mockImplementation(() => {})
        vi.spyOn(document, 'hasFocus').mockReturnValue(true)
        vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(100)
        vi.stubGlobal('ResizeObserver', class {
            constructor(private report: () => void) {}
            observe() { this.report() }
            disconnect() {}
        })
        mountPanel({ hostCapabilities: ref(PHONE) as any })
        await nextTick()
        const heights = () => post.mock.calls.map(([message]) => message as any).filter(one => one.type === 'WIDGET_CONTENT_HEIGHT').map(one => one.height)
        expect(heights()).toEqual([expect.any(Number)])
        ctrl.registerView.mock.calls[0][0].hostVisibilityReported(true)
        vi.advanceTimersByTime(1000)
        expect(document.activeElement).not.toBe(field().element)
        await field().trigger('focusin')
        expect(heights().at(-1)).toBeNull()
    })
})
