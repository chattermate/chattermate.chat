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

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

const edition = vi.hoisted(() => ({ hosted: true }))
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: () => ({
    hasEnterpriseModule: edition.hosted,
    enterpriseComponent: () => ({ template: '<div />' }),
    moduleImports: {},
  }),
}))
vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({ user: ref({ full_name: 'Sasha', email: 'sasha@example.com' }) }),
}))
vi.mock('@/composables/useMyAvatar', () => ({
  useMyAvatar: () => ({ failed: ref(false), src: ref(null), onError: vi.fn() }),
}))
vi.mock('@/composables/useNotificationSettings', () => ({
  useNotificationSettings: () => ({ settings: ref(null), isLoading: ref(false), isSaving: ref(false), save: vi.fn() }),
}))
vi.mock('@/composables/useNotifications', () => ({
  useNotifications: () => ({ hasPermission: ref(true), enableNotifications: vi.fn() }),
}))
vi.mock('@/services/user', () => ({ userService: { updateProfile: vi.fn(), getCurrentUser: vi.fn() } }))
vi.mock('@/components/auth/PasswordResetModal.vue', () => ({
  default: {
    name: 'PasswordResetModal', props: ['accountEmail'], emits: ['reset', 'close'],
    template: '<div class="reset-modal"></div>',
  },
}))

import UserSettings from '@/components/user/UserSettings.vue'

const open = () => mount(UserSettings, { global: { stubs: { 'font-awesome-icon': true } } })

describe('UserSettings password', () => {
  beforeEach(() => { edition.hosted = true })

  it('sets one by email for someone with no current password to type', async () => {
    const wrapper = open()
    await wrapper.find('.settings-form input[type="password"]').setValue('a guess')
    await wrapper.find('.password-by-email button').trigger('click')

    const modal = wrapper.findComponent({ name: 'PasswordResetModal' })
    expect(modal.props('accountEmail')).toBe('sasha@example.com')
    // A form can't hold another form
    expect(wrapper.find('form .reset-modal').exists()).toBe(false)

    modal.vm.$emit('reset', 'sasha@example.com')
    modal.vm.$emit('close')
    await wrapper.vm.$nextTick()

    expect(wrapper.find('.reset-modal').exists()).toBe(false)
    expect(wrapper.find('.saved-text').text()).toBe('Password saved')
    expect((wrapper.find('.settings-form input[type="password"]').element as HTMLInputElement).value).toBe('')
  })

  it('is not offered where no code can be emailed', () => {
    edition.hosted = false
    expect(open().find('.password-by-email').exists()).toBe(false)
  })
})
