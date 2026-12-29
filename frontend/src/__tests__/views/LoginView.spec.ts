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

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, VueWrapper, flushPromises, config } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { createRouter, createWebHistory, Router } from 'vue-router'
import LoginView from '../../views/LoginView.vue'
import { createPinia, setActivePinia } from 'pinia'

// Font Awesome is registered globally in main.ts, not in these mounts.
config.global.stubs = { ...config.global.stubs, 'font-awesome-icon': true }

// Mock the services
vi.mock('@/services/auth', () => ({
  authService: {
    login: vi.fn()
  }
}))

const SSO_MESSAGES: Record<string, string> = vi.hoisted(() => ({
  no_account: "There's no account for that email. Ask your admin to invite you.",
  email_unverified: "The provider has not verified that account's e-mail address, so it cannot be linked to a team member.",
}))

// SSO: no providers unless a test configures some
const ssoProviders = vi.hoisted(() => ({ value: [] as { key: string; label: string }[] }))
const passwordLogin = vi.hoisted(() => ({ value: true }))
// Company sign-ins by e-mail domain: none unless a test sets one up
const companySignIns = vi.hoisted(() => ({ value: {} as Record<string, { key: string; label: string; connection: string; required?: boolean }> }))
vi.mock('@/services/sso', () => ({
  ssoService: {
    getConfig: vi.fn(async () => ({ providers: ssoProviders.value, passwordLogin: passwordLogin.value })),
    discover: vi.fn(async (domain: string) => companySignIns.value[domain] ?? null),
    startUrl: vi.fn((provider: string, query: Record<string, string>) => `http://api.test/api/v1/sso/${provider}/start?${new URLSearchParams(query)}`),
    completeSignIn: vi.fn(),
    errorMessage: vi.fn((code: string | null) => SSO_MESSAGES[code ?? ''] ?? 'Single sign-on failed.'),
  },
  SSO_NO_ACCOUNT_SIGNUP_MESSAGE: "There's no account for that email yet.",
  SSO_CONSENT_MESSAGES: { granted: 'Microsoft access is approved.', refused: "Microsoft access wasn't approved." },
}))

// A sign-in that names the typed address is posted, not linked
vi.mock('@/utils/postNavigation', () => ({ navigateWithPost: vi.fn() }))

// The landing route is resolved from the real permission checks reading the
// cached user, so this drives the user rather than mocking the checks away.
const currentUser = vi.hoisted(() => ({ value: null as unknown }))

vi.mock('@/services/user', () => ({
  userService: {
    getCurrentUser: () => currentUser.value,
    setCurrentUser: vi.fn(),
    getUserId: () => 'user-1',
  },
}))

// The community edition unless a test says otherwise; the hosted one has signup
// and keeps where a visitor came from for it.
const enterprise = vi.hoisted(() => ({ value: false }))
const captureSignupAttribution = vi.hoisted(() => vi.fn())
const loadModule = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useEnterpriseFeatures', () => ({
  useEnterpriseFeatures: vi.fn(() => ({
    hasEnterpriseModule: enterprise.value,
    loadModule,
  }))
}))

// Mock forgot password composable
vi.mock('@/composables/useForgotPassword', () => ({
  useForgotPassword: vi.fn(() => ({
    isLoading: { value: false },
    error: { value: '' },
    success: { value: '' },
    currentStep: { value: 1 },
    email: { value: '' },
    otp: { value: '' },
    newPassword: { value: '' },
    confirmPassword: { value: '' },
    passwordValidation: { value: { score: 0, hasMinLength: false, hasUpperCase: false, hasLowerCase: false, hasNumber: false, hasSpecialChar: false } },
    requestPasswordReset: vi.fn(),
    verifyAndResetPassword: vi.fn(),
    resetForm: vi.fn(),
    goBackToEmailStep: vi.fn()
  }))
}))

// Mock Firebase services
vi.mock('@/services/firebase', () => ({
  messaging: {},
  requestNotificationPermission: vi.fn()
}))

vi.mock('@/composables/useNotifications', () => ({
  useNotifications: vi.fn(() => ({
    requestPermission: vi.fn(),
    hasPermission: { value: false }
  }))
}))

// Import the mocked modules
import { authService } from '@/services/auth'
import { ssoService } from '@/services/sso'
import { navigateWithPost } from '@/utils/postNavigation'
import { useForgotPassword } from '@/composables/useForgotPassword'
import { userWithPermissions } from '../fixtures/permissions'

describe('LoginView', () => {
  let wrapper: VueWrapper
  let router: Router

  beforeEach(async () => {
    // Create a fresh router instance for each test
    router = createRouter({
      history: createWebHistory(),
      routes: [
        { path: '/', name: 'home', component: { template: '<div>Home</div>' } },
        { path: '/ai-agents', name: 'ai-agents', component: { template: '<div>AI Agents</div>' } },
        { path: '/conversations', name: 'conversations', component: { template: '<div>Conversations</div>' } },
        { path: '/human-agents', name: 'human-agents', component: { template: '<div>Human Agents</div>' } },
        { path: '/settings/organization', name: 'org-settings', component: { template: '<div>Organization Settings</div>' } },
        { path: '/settings/ai-config', name: 'ai-config', component: { template: '<div>AI Config</div>' } },
        { path: '/settings/user', name: 'user-settings', component: { template: '<div>User Settings</div>' } },
        { path: '/403', name: 'forbidden', component: { template: '<div>403</div>' } },
        { path: '/signup', name: 'signup', component: { template: '<div>Signup</div>' } },
        { path: '/shopify/auth-complete', name: 'shopify-auth-complete', component: { template: '<div>Shopify</div>' } },
        { path: '/shopify/agent-selection', name: 'shopify-agent-selection', component: { template: '<div>Agent selection</div>' } }
      ]
    })

    setActivePinia(createPinia())
    vi.clearAllMocks()
    
    // Reset router to initial state and wait for it to be ready
    await router.push('/')
    await router.isReady()
    
    // A user with no grants unless a test says otherwise
    currentUser.value = userWithPermissions([])
    ssoProviders.value = []
    companySignIns.value = {}
    sessionStorage.clear()
    localStorage.clear()
    enterprise.value = false
    loadModule.mockImplementation(async (path: string) =>
      enterprise.value && path.endsWith('/useSignupAttribution.ts') ? { captureSignupAttribution } : null)
    passwordLogin.value = true
    
    wrapper = mount(LoginView, {
      global: {
        plugins: [router],
        stubs: {
          RouterView: true
        }
      }
    })

    // Wait for component to be ready
    await nextTick()
  })

  it('renders login form properly', () => {
    expect(wrapper.find('.auth-page').exists()).toBe(true)
    expect(wrapper.find('input[type="email"]').exists()).toBe(true)
    expect(wrapper.find('input[type="password"]').exists()).toBe(true)
    expect(wrapper.find('button[type="submit"]').exists()).toBe(true)
  })

  it('updates email and password inputs', async () => {
    const emailInput = wrapper.find('input[type="email"]')
    const passwordInput = wrapper.find('input[type="password"]')

    await emailInput.setValue('test@example.com')
    await passwordInput.setValue('password123')

    expect((emailInput.element as HTMLInputElement).value).toBe('test@example.com')
    expect((passwordInput.element as HTMLInputElement).value).toBe('password123')
  })

  it('shows loading state during login', async () => {
    const mockLogin = vi.fn(() => new Promise(resolve => setTimeout(resolve, 100)))
    ;(authService.login as any) = mockLogin

    await wrapper.find('input[type="email"]').setValue('test@example.com')
    await wrapper.find('input[type="password"]').setValue('password123')
    
    const submitButton = wrapper.find('button[type="submit"]')
    await submitButton.trigger('submit')

    expect(submitButton.text()).toBe('Signing in…')
    expect(submitButton.attributes('disabled')).toBeDefined()
  })

  it('handles successful login and redirects based on permissions', async () => {
    // Mock successful login
    ;(authService.login as any).mockResolvedValue({ id: 1, email: 'test@example.com' })
    
    // User can manage agents
    currentUser.value = userWithPermissions(['manage_agents'])

    await wrapper.find('input[type="email"]').setValue('test@example.com')
    await wrapper.find('input[type="password"]').setValue('password123')
    await wrapper.find('form').trigger('submit')

    // Verify login was called
    expect(authService.login).toHaveBeenCalledWith('test@example.com', 'password123')
    
    // Wait for all promises to resolve
    await flushPromises()
    
    expect(router.currentRoute.value.path).toBe('/ai-agents')
  })

  it('shows the backend message authService.login rethrows', async () => {
    // What the real service throws: a plain Error carrying the API's detail.
    ;(authService.login as any).mockRejectedValue(new Error('Incorrect email or password'))
    await wrapper.find('input[type="email"]').setValue('someone@example.com')
    await wrapper.find('input[type="password"]').setValue('wrong')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.auth-error').text()).toBe('Incorrect email or password')
  })

  it('handles login error', async () => {
    const errorMessage = 'Invalid credentials'
    ;(authService.login as any).mockRejectedValue({
      response: {
        data: {
          detail: errorMessage
        }
      }
    })

    await wrapper.find('input[type="email"]').setValue('test@example.com')
    await wrapper.find('input[type="password"]').setValue('wrong-password')
    await wrapper.find('form').trigger('submit')

    // Wait for error to be displayed
    await flushPromises()
    expect(wrapper.find('.auth-error').text()).toBe(errorMessage)
  })

  it('redirects to correct route based on permissions', async () => {
    ;(authService.login as any).mockResolvedValue({ id: 1, email: 'test@example.com' })

    const testCases = [
      { permission: 'manage_agents', route: '/ai-agents' },
      { permission: 'view_assigned_chats', route: '/conversations' },
      { permission: 'manage_users', route: '/human-agents' },
      { permission: 'view_organization', route: '/settings/organization' },
      { permission: 'view_ai_config', route: '/settings/ai-config' },
    ]

    for (const testCase of testCases) {
      currentUser.value = userWithPermissions([testCase.permission])

      // Reset router and wait for it to be ready
      await router.push('/')
      await router.isReady()
      await nextTick()

      await wrapper.find('input[type="email"]').setValue('test@example.com')
      await wrapper.find('input[type="password"]').setValue('password123')
      await wrapper.find('form').trigger('submit')

      // Wait for all promises to resolve
      await flushPromises()
      
      expect(router.currentRoute.value.path).toBe(testCase.route)
    }
  })

  // Used to land on /403 — which was not a registered route, so the user
  // silently ended up on /ai-agents, a page they had just been refused.
  it('lands a permissionless user on their own settings, never on 403', async () => {
    ;(authService.login as any).mockResolvedValue({ id: 1, email: 'test@example.com' })
    currentUser.value = userWithPermissions([])

    await wrapper.find('input[type="email"]').setValue('test@example.com')
    await wrapper.find('input[type="password"]').setValue('password123')
    await wrapper.find('form').trigger('submit')

    // Wait for all promises to resolve
    await flushPromises()
    
    expect(router.currentRoute.value.path).toBe('/settings/user')
  })

  // --- single sign-on -------------------------------------------------------

  // Mount at `path` with window.location.href assignments captured instead of followed.
  const remountCapturingNavigation = async (path: string) => {
    const assign = vi.fn()
    const original = window.location
    wrapper.unmount()
    await router.push(path)
    Object.defineProperty(window, 'location', { value: { ...original, search: original.search, set href(url: string) { assign(url) } }, writable: true, configurable: true })
    const restore = () => Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
    wrapper = mount(LoginView, { global: { plugins: [router], stubs: { RouterView: true } } })
    await flushPromises()
    return { assign, restore }
  }

  const remountAt = async (path: string) => {
    wrapper.unmount()
    await router.push(path)
    wrapper = mount(LoginView, { global: { plugins: [router], stubs: { RouterView: true } } })
    await flushPromises()
  }

  it('shows no SSO buttons when no provider is configured', async () => {
    await flushPromises()
    expect(wrapper.find('.sso-btn').exists()).toBe(false)
    expect(wrapper.find('.auth-divider').exists()).toBe(false)
  })

  it('offers one button per configured provider and sends the browser to the backend', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }, { key: 'microsoft', label: 'Microsoft' }]
    await remountAt('/?redirect=/conversations')
    const buttons = wrapper.findAll('.sso-btn')
    expect(buttons.map(b => b.text())).toEqual(['Continue with Google', 'Continue with Microsoft'])

    const assign = vi.fn()
    const original = window.location
    Object.defineProperty(window, 'location', { value: { ...original, set href(url: string) { assign(url) } }, writable: true, configurable: true })
    try {
      await buttons[1].trigger('click')
      // The login page's own query goes along; the backend hands it back.
      expect(ssoService.startUrl).toHaveBeenCalledWith('microsoft', { redirect: '/conversations' }, undefined)
      expect(assign).toHaveBeenCalledWith('http://api.test/api/v1/sso/microsoft/start?redirect=%2Fconversations')
    } finally {
      Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
    }
  })

  it("says so when a directory admin approved Microsoft access, and signs no one in", async () => {
    await remountAt('/?sso_consent=granted')
    expect(wrapper.find('.auth-notice').text()).toBe('Microsoft access is approved.')
    expect(wrapper.find('.auth-error').exists()).toBe(false)
    expect(ssoService.completeSignIn).not.toHaveBeenCalled()
    // Dropped, so a reload doesn't say it again
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('says so when the approval was not given', async () => {
    await remountAt('/?sso_consent=refused')
    expect(wrapper.find('.auth-error').text()).toBe("Microsoft access wasn't approved.")
    expect(wrapper.find('.auth-notice').exists()).toBe(false)
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('completes a sign-in when the backend sends the browser back with sso=ok', async () => {
    currentUser.value = userWithPermissions(['manage_agents'])
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    await remountAt('/?sso=ok')
    expect(ssoService.completeSignIn).toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/ai-agents')
  })

  it('lands on the requested page after a sign-in that started with ?redirect=', async () => {
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    await remountAt('/?sso=ok&redirect=%2Fconversations')
    expect(router.currentRoute.value.path).toBe('/conversations')
  })

  describe('a page to return to that is too long for the backend to carry', () => {
    // The backend carries ?redirect= only up to 256 characters; the WordPress
    // plugin's connect page is longer. The page keeps it for the round trip.
    const LONG = `/conversations?from=${'x'.repeat(300)}`

    const startSignIn = async () => {
      ssoProviders.value = [{ key: 'google', label: 'Google' }]
      await remountAt(`/?redirect=${encodeURIComponent(LONG)}`)
      const original = window.location
      Object.defineProperty(window, 'location', { value: { ...original, set href(_url: string) {} }, writable: true, configurable: true })
      try {
        await wrapper.find('.sso-btn').trigger('click')
      } finally {
        Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
      }
    }

    beforeEach(() => sessionStorage.clear())

    it('still lands on it when the backend comes back without it', async () => {
      ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
      await startSignIn()
      await remountAt('/?sso=ok')
      expect(router.currentRoute.value.fullPath).toBe(LONG)
      // Used once: a later sign-in starts clean
      expect(sessionStorage.getItem('sso_redirect')).toBeNull()
    })

    it('is dropped by a fresh visit, so an abandoned sign-in sends no one there later', async () => {
      currentUser.value = userWithPermissions(['manage_agents'])
      ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
      await startSignIn()
      await remountAt('/?sso_error=cancelled')
      await remountAt('/')
      await remountAt('/?sso=ok')
      expect(router.currentRoute.value.path).toBe('/ai-agents')
    })

    it('never sends anyone to another site, whatever was kept', async () => {
      currentUser.value = userWithPermissions(['manage_agents'])
      ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
      sessionStorage.setItem('sso_redirect', JSON.stringify({ redirect: '//evil.example/x', at: Date.now() }))
      await remountAt('/?sso=ok')
      expect(router.currentRoute.value.path).toBe('/ai-agents')
    })
  })

  it('finishes the Shopify install flow after a sign-in that started from it', async () => {
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    await remountAt('/?sso=ok&shopify_flow=1&shop=s.myshopify.com&shop_id=7&host=aG9zdA')
    expect(router.currentRoute.value.path).toBe('/shopify/auth-complete')
    expect(router.currentRoute.value.query).toEqual({ shop: 's.myshopify.com', shop_id: '7', host: 'aG9zdA' })
  })

  it('completes a sign-in without waiting for the provider list', async () => {
    ;(ssoService.getConfig as any).mockReturnValueOnce(new Promise(() => {}))
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    await remountAt('/?sso=ok&redirect=%2Fconversations')
    expect(router.currentRoute.value.path).toBe('/conversations')
  })

  it('says it is completing the sign-in even before the providers load', async () => {
    ;(ssoService.getConfig as any).mockReturnValueOnce(new Promise(() => {}))
    ;(ssoService.completeSignIn as any).mockReturnValueOnce(new Promise(() => {}))
    await remountAt('/?sso=ok')
    expect(wrapper.find('.sso-status').text()).toBe('Completing sign-in…')
  })

  it('reports a failed session pickup and stays on the login page', async () => {
    ;(ssoService.completeSignIn as any).mockRejectedValueOnce(new Error('401'))
    await remountAt('/?sso=ok')
    expect(router.currentRoute.value.path).toBe('/')
    expect(wrapper.find('.auth-error').text()).toContain('Single sign-on failed')
    expect(wrapper.find('.sso-status').exists()).toBe(false)
  })

  it('explains an sso_error instead of signing in', async () => {
    await remountAt('/?sso_error=no_account')
    expect(ssoService.completeSignIn).not.toHaveBeenCalled()
    expect(wrapper.find('.auth-error').text()).toContain('Ask your admin to invite you')
  })

  it('shows the redirect on the clicked provider button, not on the password button', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    await remountAt('/')
    const original = window.location
    Object.defineProperty(window, 'location', { value: { ...original, set href(_url: string) {} }, writable: true, configurable: true })
    try {
      await wrapper.find('.sso-btn').trigger('click')
      expect(wrapper.find('.sso-btn').text()).toBe('Redirecting to Google…')
      expect(wrapper.find('.auth-submit').text()).toBe('Sign In')
      expect(wrapper.find('.auth-submit').attributes('disabled')).toBeDefined()
    } finally {
      Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
    }
  })

  it('leads with SSO once an operator made it the way in, keeping the password a click away', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    passwordLogin.value = false
    await remountAt('/')
    expect(wrapper.find('#email').exists()).toBe(false)
    expect(wrapper.find('.auth-submit').exists()).toBe(false)
    expect(wrapper.find('.auth-divider').exists()).toBe(false)
    expect(wrapper.find('.sso-btn').text()).toBe('Continue with Google')

    // Someone who hasn't linked an account yet still has their password.
    await wrapper.find('.password-toggle').trigger('click')
    expect(wrapper.find('#email').exists()).toBe(true)
    expect(wrapper.find('.auth-submit').exists()).toBe(true)
    expect(wrapper.find('.auth-divider').exists()).toBe(true)
    expect(wrapper.find('.password-toggle').exists()).toBe(false)
  })

  it('puts the cursor in the e-mail field when the password form is opened', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    passwordLogin.value = false
    wrapper.unmount()
    await router.push('/')
    wrapper = mount(LoginView, { attachTo: document.body, global: { plugins: [router], stubs: { RouterView: true } } })
    await flushPromises()
    await wrapper.find('.password-toggle').trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.find('#email').element)
    wrapper.unmount() // attached to the document, so take it off again
  })

  it('disables every provider button while one is redirecting', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }, { key: 'microsoft', label: 'Microsoft' }]
    await remountAt('/')
    const original = window.location
    Object.defineProperty(window, 'location', { value: { ...original, set href(_url: string) {} }, writable: true, configurable: true })
    try {
      await wrapper.findAll('.sso-btn')[0].trigger('click')
      const [google, microsoft] = wrapper.findAll('.sso-btn')
      expect(google.attributes('aria-busy')).toBe('true')
      expect(google.attributes('disabled')).toBeDefined()
      expect(microsoft.attributes('disabled')).toBeDefined()
      expect(microsoft.attributes('aria-busy')).toBeUndefined()
      expect(microsoft.text()).toBe('Continue with Microsoft')
    } finally {
      Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
    }
  })

  it('offers no password toggle while the form already leads', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    await remountAt('/')
    expect(wrapper.find('#email').exists()).toBe(true)
    expect(wrapper.find('.password-toggle').exists()).toBe(false)
  })

  it('hides SSO inside the embedded Shopify app, where the providers cannot load', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    passwordLogin.value = false
    await remountAt('/?embedded=true&shop_id=7')
    expect(wrapper.find('.sso-btn').exists()).toBe(false)
    expect(wrapper.find('#email').exists()).toBe(true)
  })

  it('hides SSO when the login page is framed', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    const top = Object.getOwnPropertyDescriptor(window, 'top')
    Object.defineProperty(window, 'top', { value: {}, configurable: true })
    try {
      await remountAt('/')
      expect(wrapper.find('.sso-btn').exists()).toBe(false)
    } finally {
      if (top) Object.defineProperty(window, 'top', top)
    }
  })

  it('never follows a return_to that leaves the dashboard', async () => {
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    const { assign, restore } = await remountCapturingNavigation(
      '/?sso=ok&shopify_flow=1&shop=s.myshopify.com&shop_id=7&host=aG9zdA&return_to=https%3A%2F%2Fevil.example%2F')
    try {
      expect(assign).not.toHaveBeenCalled()
      expect(router.currentRoute.value.path).toBe('/shopify/auth-complete')
      expect(router.currentRoute.value.query.return_to).toBeUndefined()
    } finally {
      restore()
    }
  })

  it('follows a return_to that is a page of the dashboard', async () => {
    ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
    const { assign, restore } = await remountCapturingNavigation(
      '/?sso=ok&shopify_flow=1&shop_id=7&return_to=%2Fshopify%2Fagent-selection%3Fshop_id%3D7')
    try {
      expect(assign).not.toHaveBeenCalled()
      expect(router.currentRoute.value.fullPath).toBe('/shopify/agent-selection?shop_id=7')
    } finally {
      restore()
    }
  })

  it.each(['%2F%2Fevil.example', '%40evil.example', 'https%3A%2F%2Fevil.example'])(
    'lands on the dashboard, nowhere else, for ?redirect=%s', async (redirect) => {
      currentUser.value = userWithPermissions(['manage_agents'])
      ;(ssoService.completeSignIn as any).mockResolvedValue({ id: 1, email: 'sso@example.com' })
      const { assign, restore } = await remountCapturingNavigation(`/?sso=ok&redirect=${redirect}`)
      try {
        expect(assign).not.toHaveBeenCalled()
        expect(router.currentRoute.value.path).toBe('/ai-agents')
      } finally {
        restore()
      }
    })

  it('drops the return markers from the address so a reload does not repeat them', async () => {
    await remountAt('/?sso_error=no_account&redirect=%2Fconversations')
    expect(router.currentRoute.value.query).toEqual({ redirect: '/conversations' })
    ;(ssoService.completeSignIn as any).mockRejectedValueOnce(new Error('401'))
    await remountAt('/?sso=ok&shop_id=7')
    expect(router.currentRoute.value.query).toEqual({ shop_id: '7' })
  })

  it('reports an error even when the address also says sso=ok', async () => {
    await remountAt('/?sso=ok&sso_error=no_account')
    expect(ssoService.completeSignIn).not.toHaveBeenCalled()
    expect(wrapper.find('.auth-error').text()).toContain('Ask your admin to invite you')
  })

  it('shows an SSO error inside the Shopify app, where there are no SSO buttons', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    await remountAt('/?embedded=true&sso_error=no_account')
    expect(wrapper.find('.auth-error').text()).toContain('Ask your admin to invite you')
    expect(wrapper.find('.sso-btn').exists()).toBe(false)
    expect(wrapper.find('#email').exists()).toBe(true)
  })

  it('frees the buttons when the browser brings the page back from the provider', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    await remountAt('/')
    const original = window.location
    Object.defineProperty(window, 'location', { value: { ...original, set href(_url: string) {} }, writable: true, configurable: true })
    try {
      await wrapper.find('.sso-btn').trigger('click')
      expect(wrapper.find('.sso-btn').attributes('disabled')).toBeDefined()
      window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
      await nextTick()
      expect(wrapper.find('.sso-btn').attributes('disabled')).toBeUndefined()
    } finally {
      Object.defineProperty(window, 'location', { value: original, writable: true, configurable: true })
    }
  })

  it('keeps the controls out of sight until it knows which way the page leads', async () => {
    let answer: (config: unknown) => void = () => {}
    ;(ssoService.getConfig as any).mockReturnValueOnce(new Promise(resolve => { answer = resolve }))
    await remountAt('/')
    expect(wrapper.find('.auth-body').classes()).toContain('is-pending')
    answer({ providers: [{ key: 'google', label: 'Google' }], passwordLogin: false })
    await flushPromises()
    expect(wrapper.find('.auth-body').classes()).not.toContain('is-pending')
    expect(wrapper.find('#email').exists()).toBe(false)
  })

  it('shows why a linked account\'s password is refused in SSO-only mode', async () => {
    ssoProviders.value = [{ key: 'google', label: 'Google' }]
    passwordLogin.value = false
    await remountAt('/')
    ;(authService.login as any) = vi.fn().mockRejectedValue(new Error('Password sign-in is switched off for your account. Use single sign-on.'))
    await wrapper.find('.password-toggle').trigger('click')
    await wrapper.find('#email').setValue('a@example.com')
    await wrapper.find('#password').setValue('secret')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.auth-error').text()).toContain('Use single sign-on')
  })

  it('keeps the password form when SSO-only is set but no provider is configured', async () => {
    passwordLogin.value = false
    await remountAt('/')
    expect(wrapper.find('#email').exists()).toBe(true)
    expect(wrapper.find('.auth-submit').exists()).toBe(true)
  })
  describe('signup, for people with no account yet', () => {
    const NO_ACCOUNT_YET = "There's no account for that email yet."

    it('the community edition, with no signup, says to ask for an invite', async () => {
      await remountAt('/?sso_error=no_account')
      expect(wrapper.find('.auth-error').text()).toBe(SSO_MESSAGES.no_account)
      expect(wrapper.find('.auth-error-link').exists()).toBe(false)
      expect(wrapper.find('.signup-prompt').exists()).toBe(false)
    })

    it('with signup, a sign-in that found no account offers it, keeping the page to return to', async () => {
      enterprise.value = true
      await remountAt('/?sso_error=no_account&redirect=%2Fconversations')
      const offer = wrapper.find('.auth-error')
      expect(offer.text()).toBe(`${NO_ACCOUNT_YET} Sign up`)
      expect(offer.attributes('role')).toBe('alert')

      await offer.find('.auth-error-link').trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/signup')
      expect(router.currentRoute.value.query).toEqual({ redirect: '/conversations' })
    })

    it('with signup, an error for an existing account is shown as it is, with no offer', async () => {
      enterprise.value = true
      await remountAt('/?sso_error=email_unverified')
      expect(wrapper.find('.auth-error').text()).toBe(SSO_MESSAGES.email_unverified)
      expect(wrapper.find('.auth-error-link').exists()).toBe(false)
    })

    it('the offer gives way to a password sign-in: its error, then its success', async () => {
      enterprise.value = true
      currentUser.value = userWithPermissions(['manage_agents'])
      await remountAt('/?sso_error=no_account')
      ;(authService.login as any) = vi.fn()
        .mockRejectedValueOnce(new Error('Invalid email or password'))
        .mockResolvedValueOnce({ id: 1 })
      await wrapper.find('#email').setValue('a@example.com')
      await wrapper.find('#password').setValue('secret')

      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(wrapper.findAll('.auth-error')).toHaveLength(1)
      expect(wrapper.find('.auth-error').text()).toBe('Invalid email or password')
      expect(wrapper.find('.auth-error-link').exists()).toBe(false)

      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/ai-agents')
    })

    it('the offer is gone once a submitted password sign-in starts', async () => {
      enterprise.value = true
      await remountAt('/?sso_error=no_account')
      ;(authService.login as any) = vi.fn(() => new Promise(() => {}))
      await wrapper.find('#email').setValue('a@example.com')
      await wrapper.find('#password').setValue('secret')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(wrapper.find('.auth-error').exists()).toBe(false)
    })

    it('a reload does not bring the offer back', async () => {
      enterprise.value = true
      await remountAt('/?sso_error=no_account')
      expect(wrapper.find('.auth-error-link').exists()).toBe(true)
      await remountAt(router.currentRoute.value.fullPath)
      expect(wrapper.find('.auth-error').exists()).toBe(false)
    })

    it.each(['utm_source=chatgpt.com', 'ref=producthunt', 'utm_campaign=launch&utm_medium=email'])(
      'with signup, a visitor a tagged link brought (?%s) sees signup first', async (tags) => {
        enterprise.value = true
        await remountAt(`/?${tags}`)
        const callout = wrapper.find('.signup-callout')
        expect(callout.text()).toBe('New to ChatterMate? Create a free account')
        expect(wrapper.find('.signup-prompt').exists()).toBe(false)

        await callout.find('.signup-link').trigger('click')
        await flushPromises()
        expect(router.currentRoute.value.path).toBe('/signup')
      })

    it('with signup, an untagged visit keeps signup at the foot of the page, and keeps no source', async () => {
      enterprise.value = true
      await remountAt('/?utm_source=')
      expect(wrapper.find('.signup-callout').exists()).toBe(false)
      expect(wrapper.find('.signup-prompt').text()).toContain('Sign up')
      expect(captureSignupAttribution).not.toHaveBeenCalled()
    })

    it('a framed login page is not offered signup up top', async () => {
      enterprise.value = true
      const top = Object.getOwnPropertyDescriptor(window, 'top')
      Object.defineProperty(window, 'top', { value: {}, configurable: true })
      try {
        await remountAt('/?utm_source=chatgpt.com')
        expect(wrapper.find('.signup-callout').exists()).toBe(false)
        expect(captureSignupAttribution).not.toHaveBeenCalled()
      } finally {
        if (top) Object.defineProperty(window, 'top', top)
      }
    })

    it.each(['shopify_flow=1&shop_id=7', 'embedded=true&shop_id=7'])(
      'a Shopify sign-in (?%s) is not offered signup up top', async (flow) => {
        enterprise.value = true
        await remountAt(`/?utm_source=shopify&${flow}`)
        expect(wrapper.find('.signup-callout').exists()).toBe(false)
        expect(captureSignupAttribution).not.toHaveBeenCalled()
      })

    it('the community edition shows no signup to tagged visitors', async () => {
      await remountAt('/?utm_source=chatgpt.com')
      expect(wrapper.find('.signup-callout').exists()).toBe(false)
      expect(wrapper.find('.signup-prompt').exists()).toBe(false)
      expect(captureSignupAttribution).not.toHaveBeenCalled()
    })

    it('with signup, keeps where the visitor came from for a signup through Google or Microsoft', async () => {
      enterprise.value = true
      await remountAt('/?utm_source=chatgpt.com')
      expect(loadModule).toHaveBeenCalledWith('/src/modules/enterprise/composables/useSignupAttribution.ts')
      expect(captureSignupAttribution).toHaveBeenCalledWith({ utm_source: 'chatgpt.com' })
    })

    it('still works when where the visitor came from cannot be kept', async () => {
      enterprise.value = true
      loadModule.mockRejectedValue(new Error('chunk failed to load'))
      await remountAt('/?utm_source=chatgpt.com')
      expect(wrapper.find('.signup-callout').exists()).toBe(true)
    })
  })

  describe('after a password reset', () => {
    // The real composable's refs: closing the dialog clears its form, address included
    const resetWith = (address: string) => {
      const email = ref('')
      vi.mocked(useForgotPassword).mockReturnValueOnce({
        isLoading: ref(false), error: ref(''), success: ref('Password reset.'),
        currentStep: ref(2), email, otp: ref('123456'),
        newPassword: ref('E2e-New-Passw0rd!'), confirmPassword: ref('E2e-New-Passw0rd!'),
        passwordValidation: ref({ score: 4, hasMinLength: true, hasUpperCase: true, hasLowerCase: true, hasNumber: true, hasSpecialChar: true }),
        requestPasswordReset: vi.fn(),
        verifyAndResetPassword: vi.fn(async () => true),
        resetForm: vi.fn(() => { email.value = '' }),
        goBackToEmailStep: vi.fn(),
      } as any)
      return { setAddress: () => { email.value = address } }
    }

    const resetPassword = async (address: string) => {
      enterprise.value = true
      const { setAddress } = resetWith(address)
      await remountAt('/')
      await wrapper.find('.forgot-link').trigger('click')
      setAddress()
      await nextTick()
      // Only the dialog's own timer: flushPromises needs the real ones
      vi.useFakeTimers({ toFake: ['setTimeout'] })
      await wrapper.findAll('button').find((b) => b.text() === 'Reset Password')!.trigger('click')
      for (let i = 0; i < 3; i++) await Promise.resolve()
    }

    afterEach(() => { vi.useRealTimers() })

    it('fills in the address they reset when the dialog closes itself', async () => {
      await resetPassword('sasha@example.com')

      vi.advanceTimersByTime(2000)
      await nextTick()

      expect(wrapper.find('.modal-overlay').exists()).toBe(false)
      expect((wrapper.find('#email').element as HTMLInputElement).value).toBe('sasha@example.com')
    })

    it('keeps what they typed after closing the dialog themselves', async () => {
      await resetPassword('sasha@example.com')
      await wrapper.find('.modal-overlay button[aria-label="Close"]').trigger('click')
      await wrapper.find('#email').setValue('typed@example.com')

      vi.advanceTimersByTime(2000)
      await nextTick()

      expect((wrapper.find('#email').element as HTMLInputElement).value).toBe('typed@example.com')
    })
  })
  // --- company sign-in (an organization's own directory, by e-mail domain) ----

  describe('company sign-in', () => {
    const ACME = { key: 'microsoft', label: 'Microsoft', connection: '6f1c2a1e-0d7b-4c55-9a51-2f6b9b1d0c11' }

    const typeAddress = async (address: string) => {
      await wrapper.find('#email').setValue(address)
      // The lookup waits for typing to stop
      await new Promise((resolve) => setTimeout(resolve, 400))
      await flushPromises()
    }

    beforeEach(() => {
      companySignIns.value = { 'acme.example': ACME }
      ssoProviders.value = [{ key: 'google', label: 'Google' }]
    })

    it('replaces the password and the other buttons once the address is on its domain', async () => {
      await remountAt('/')
      expect(wrapper.find('#password').exists()).toBe(true)

      await typeAddress('ana@acme.example')

      expect(ssoService.discover).toHaveBeenCalledWith('acme.example')
      expect(wrapper.find('#password').exists()).toBe(false)
      expect(wrapper.find('button[type="submit"]').exists()).toBe(false)
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Microsoft'])
    })

    it('sends only the domain, once per domain', async () => {
      await remountAt('/')
      await typeAddress('ana@acme.example')
      await typeAddress('bo@acme.example')
      expect((ssoService.discover as any).mock.calls).toEqual([['acme.example']])
    })

    it('leaves other domains as they were', async () => {
      await remountAt('/')
      await typeAddress('ana@other.example')
      expect(wrapper.find('#password').exists()).toBe(true)
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Google'])
    })

    it('starts the sign-in with the connection, and remembers it on this device', async () => {
      const { assign, restore } = await remountCapturingNavigation('/?redirect=/conversations')
      try {
        await typeAddress('ana@acme.example')
        await wrapper.find('.sso-btn').trigger('click')
        expect(ssoService.startUrl).toHaveBeenCalledWith('microsoft', { redirect: '/conversations' }, ACME.connection)
        // The typed address takes Microsoft straight to that account, posted
        // so it stays out of the URL
        expect(navigateWithPost).toHaveBeenCalledWith(
          'http://api.test/api/v1/sso/microsoft/start?redirect=%2Fconversations', { login_hint: 'ana@acme.example' })
        expect(assign).not.toHaveBeenCalled()
        expect(JSON.parse(localStorage.getItem('company_sign_in')!)).toEqual({ domain: 'acme.example' })
      } finally {
        restore()
      }
    })

    it('starts it on Enter in the address field too', async () => {
      const { restore } = await remountCapturingNavigation('/')
      try {
        await typeAddress('ana@acme.example')
        await wrapper.find('form').trigger('submit')
        expect(authService.login).not.toHaveBeenCalled()
        expect(ssoService.startUrl).toHaveBeenCalledWith('microsoft', {}, ACME.connection)
      } finally {
        restore()
      }
    })

    it('keeps the password one click away', async () => {
      await remountAt('/')
      await typeAddress('admin@acme.example')
      await wrapper.findAll('button').find((b) => b.text() === 'Use password instead')!.trigger('click')
      expect(wrapper.find('#password').exists()).toBe(true)
      expect(wrapper.find('button[type="submit"]').exists()).toBe(true)
    })

    it('offers no other provider for its domain, even with the password chosen', async () => {
      await remountAt('/')
      await typeAddress('admin@acme.example')
      expect(wrapper.find('.auth-divider').exists()).toBe(false)
      await wrapper.findAll('button').find((b) => b.text() === 'Use password instead')!.trigger('click')
      expect(wrapper.findAll('.sso-btn')).toHaveLength(0)
      expect(wrapper.find('.auth-divider').exists()).toBe(false)

      // Another domain gets the usual page back
      await typeAddress('ana@other.example')
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Google'])
    })

    it('keeps only a quiet admin sign-in when the organization requires its sign-in', async () => {
      companySignIns.value = { 'acme.example': { ...ACME, required: true } }
      await remountAt('/')
      await typeAddress('ana@acme.example')
      const labels = wrapper.findAll('button').map((b) => b.text())
      expect(labels).not.toContain('Use password instead')
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Microsoft'])

      await wrapper.findAll('button').find((b) => b.text() === 'Admin sign-in')!.trigger('click')
      expect(wrapper.find('#password').exists()).toBe(true)
      expect(wrapper.findAll('.sso-btn')).toHaveLength(0)
    })

    it('goes back from the password to the company sign-in, clearing its error', async () => {
      companySignIns.value = { 'acme.example': { ...ACME, required: true } }
      await remountAt('/')
      await typeAddress('ana@acme.example')
      const button = (text: string) => wrapper.findAll('button').find((b) => b.text() === text)
      expect(button('Use Microsoft instead')).toBeUndefined()

      await button('Admin sign-in')!.trigger('click')
      vi.mocked(authService.login).mockRejectedValueOnce(new Error('Your organization signs in with Microsoft.'))
      await wrapper.find('#password').setValue('Secret123!')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(wrapper.find('.auth-error').text()).toContain('signs in with Microsoft')

      await button('Use Microsoft instead')!.trigger('click')
      expect(wrapper.find('.auth-error').exists()).toBe(false)
      expect(wrapper.find('#password').exists()).toBe(false)
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Microsoft'])
    })

    it('offers no other provider with a remembered sign-in either', async () => {
      localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'acme.example' }))
      await remountAt('/')
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Microsoft'])
      expect(wrapper.find('.auth-divider').exists()).toBe(false)
    })

    it('leads with the remembered sign-in on the next visit, if it is still there', async () => {
      localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'acme.example' }))
      await remountAt('/')
      expect(ssoService.discover).toHaveBeenCalledWith('acme.example')
      expect(wrapper.find('#email').exists()).toBe(false)
      expect(wrapper.findAll('.sso-btn').map((b) => b.text())).toEqual(['Continue with Microsoft'])

      await wrapper.findAll('button').find((b) => b.text() === 'Use another account')!.trigger('click')
      expect(localStorage.getItem('company_sign_in')).toBeNull()
      expect(wrapper.find('#email').exists()).toBe(true)
    })

    it('lets the person pick the account for a remembered sign-in, with no address typed', async () => {
      localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'acme.example' }))
      const { assign, restore } = await remountCapturingNavigation('/')
      try {
        await wrapper.find('.sso-btn').trigger('click')
        expect(navigateWithPost).not.toHaveBeenCalled()
        expect(assign).toHaveBeenCalledWith('http://api.test/api/v1/sso/microsoft/start?')
      } finally {
        restore()
      }
    })

    it('forgets a remembered sign-in that was removed', async () => {
      localStorage.setItem('company_sign_in', JSON.stringify({ domain: 'gone.example' }))
      await remountAt('/')
      expect(wrapper.find('#email').exists()).toBe(true)
      expect(localStorage.getItem('company_sign_in')).toBeNull()
    })

    it('is not offered in a frame, where the provider cannot load', async () => {
      await remountAt('/?embedded=true')
      await typeAddress('ana@acme.example')
      expect(wrapper.find('#password').exists()).toBe(true)
    })
  })
})
