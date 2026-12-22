import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { useElementWidth } from '@/composables/useElementWidth'

type Callback = (entries: { contentRect: { width: number } }[]) => void

class FakeObserver {
    static last: FakeObserver | null = null
    observed: Element[] = []
    disconnected = false
    constructor(public callback: Callback) { FakeObserver.last = this }
    observe(el: Element) { this.observed.push(el) }
    disconnect() { this.disconnected = true }
    report(width: number) { this.callback([{ contentRect: { width } }]) }
}

describe('useElementWidth', () => {
    afterEach(() => vi.unstubAllGlobals())

    const host = (show = ref(true)) => {
        let width!: ReturnType<typeof useElementWidth>
        const wrapper = mount(defineComponent({
            setup() {
                const el = ref<HTMLElement | null>(null)
                width = useElementWidth(el)
                return () => (show.value ? h('div', { ref: el }) : null)
            },
        }))
        return { wrapper, width: () => width.value, show }
    }

    it('follows the element as it resizes', async () => {
        vi.stubGlobal('ResizeObserver', FakeObserver)
        const { width } = host()
        await nextTick()
        expect(FakeObserver.last?.observed).toHaveLength(1)
        FakeObserver.last!.report(412.4)
        expect(width()).toBe(412)
    })

    it('stops watching an element that leaves the page, and when unmounted', async () => {
        vi.stubGlobal('ResizeObserver', FakeObserver)
        const { wrapper, width, show } = host()
        await nextTick()
        const first = FakeObserver.last!
        first.report(500)
        show.value = false
        await nextTick()
        expect(first.disconnected).toBe(true)
        expect(width()).toBeNull()
        show.value = true
        await nextTick()
        const second = FakeObserver.last!
        expect(second).not.toBe(first)
        wrapper.unmount()
        expect(second.disconnected).toBe(true)
    })

    it('stays unknown without ResizeObserver', async () => {
        vi.stubGlobal('ResizeObserver', undefined)
        const { width } = host()
        await nextTick()
        expect(width()).toBeNull()
    })
})
