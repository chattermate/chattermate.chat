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

import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import JourneyPlan from '@/webclient/JourneyPlan.vue'

/** The journey card: folding it hides it for now; its button ends the journey (#537). */

const progress = {
    name: 'Set up billing', title: 'Open billing', index: 0, count: 3,
    titles: ['Open billing', 'Open invoices', 'Send an invoice'], skippable: true, finished: false,
}

const mountPlan = () => mount(JourneyPlan, { props: { progress } as any })
const head = (wrapper: ReturnType<typeof mountPlan>) => wrapper.find('.cm-plan-head')

describe('JourneyPlan', () => {
    it('folds and unfolds without ending the journey', async () => {
        const wrapper = mountPlan()
        await head(wrapper).trigger('click')
        expect(wrapper.find('.cm-plan-steps').exists()).toBe(true)
        await head(wrapper).trigger('click')
        expect(wrapper.find('.cm-plan-steps').exists()).toBe(false)
        expect(wrapper.emitted('end')).toBeUndefined()
    })

    it('says it ends the guide, and ends it', async () => {
        const wrapper = mountPlan()
        await head(wrapper).trigger('click')
        const end = wrapper.findAll('.cm-plan-actions button').find(b => b.text() === 'End guide')
        expect(end).toBeDefined()
        expect(wrapper.text()).not.toContain('Hide guide')
        await end!.trigger('click')
        expect(wrapper.emitted('end')).toHaveLength(1)
    })
})
