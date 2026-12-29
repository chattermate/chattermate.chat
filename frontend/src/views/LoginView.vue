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
import { computed, nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import { authService } from '@/services/auth'
import { resolveLandingRoute } from '@/router/landing'
import { isInternalPath } from '@/utils/validators'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import { useForgotPassword } from '@/composables/useForgotPassword'
import { useSsoSignIn } from '@/composables/useSsoSignIn'
import { useCompanySignIn } from '@/composables/useCompanySignIn'
import { useLoginSignupOffer } from '@/composables/useLoginSignupOffer'
import { SSO_NO_ACCOUNT_SIGNUP_MESSAGE } from '@/services/sso'
import InstallPrompt from '@/components/pwa/InstallPrompt.vue'
import SsoButtons from '@/components/auth/SsoButtons.vue'
import BrandMark from '@/components/common/BrandMark.vue'
import { apiPath } from '@/config/api'
import type { AxiosError } from 'axios'
interface ErrorResponse {
    detail: string
}

const router = useRouter()
const { loadModule, hasEnterpriseModule } = useEnterpriseFeatures()

const trackLogin = async (method: string) => {
  const mod = await loadModule('/src/modules/enterprise/utils/analytics.ts') as any
  mod?.trackLogin?.(method)
}
const email = ref('')
const password = ref('')
const error = ref('')
const notice = ref('')
const isLoading = ref(false)
// Signup, for people with no account yet (on an edition that has signup)
const { noAccount, referred, offerAfterSsoError, dismiss: dismissSignupOffer } = useLoginSignupOffer({
    hasSignup: hasEnterpriseModule,
    loadModule,
})
// Declared before useSsoSignIn: a sign-in coming back with an error sets it on mount.
const {
    providers: ssoProviders, passwordLogin, configLoaded: ssoConfigLoaded, available: ssoAvailable,
    leads: ssoFirst, redirecting: ssoRedirecting, completing: ssoCompleting, start: startSso, embeddedOrFramed,
} = useSsoSignIn({
    onSignedIn: () => {
        trackLogin('sso')
        continueAfterLogin()
    },
    onError: (message, code) => { error.value = offerAfterSsoError(code) ? '' : message },
    onNotice: (message) => { notice.value = message },
})
// The organization's own sign-in, found from the address's domain
const {
    offer: companyOffer, leads: companyLeads, fromMemory: companyFromMemory, required: companyRequired,
    usePassword: useCompanyPassword, useCompany: useCompanyOffer, remember: rememberCompany, forget: forgetCompany,
} = useCompanySignIn({ email, enabled: !embeddedOrFramed })
// The password's error ("your organization signs in with…") is answered by going back
const backToCompanySignIn = () => {
    error.value = ''
    useCompanyOffer()
}
const companyProviders = computed(() => (companyOffer.value ? [companyOffer.value] : []))
const startCompanySignIn = () => {
    if (!companyOffer.value) return
    rememberCompany()
    // The typed address takes Microsoft straight to that account; a sign-in
    // offered from memory (nothing typed) lets the person pick one.
    startSso(companyOffer.value, companyFromMemory.value ? undefined : email.value.trim())
}

const passwordFormOpened = ref(false)
const showPasswordForm = computed(() => passwordLogin.value || passwordFormOpened.value || !ssoAvailable.value)
const emailInput = ref<HTMLInputElement | null>(null)
const openPasswordForm = async () => {
    passwordFormOpened.value = true
    await nextTick()
    emailInput.value?.focus()
}
// SSO has its own progress states so the password button never says "Signing in…" for it.
const busy = computed(() => isLoading.value || ssoRedirecting.value !== '' || ssoCompleting.value)

// Forgot password composable - only initialize if enterprise module is available
const showForgotPasswordModal = ref(false)
const forgotPassword = hasEnterpriseModule ? useForgotPassword() : null

// Destructure with fallbacks for when enterprise module is not available
const isForgotPasswordLoading = forgotPassword?.isLoading ?? ref(false)
const forgotPasswordError = forgotPassword?.error ?? ref('')
const forgotPasswordSuccess = forgotPassword?.success ?? ref('')
const forgotPasswordStep = forgotPassword?.currentStep ?? ref(1)
const forgotPasswordEmail = forgotPassword?.email ?? ref('')
const forgotPasswordOtp = forgotPassword?.otp ?? ref('')
const newPassword = forgotPassword?.newPassword ?? ref('')
const confirmPassword = forgotPassword?.confirmPassword ?? ref('')
const passwordValidation = forgotPassword?.passwordValidation ?? ref({
    score: 0,
    hasMinLength: false,
    hasUpperCase: false,
    hasLowerCase: false,
    hasNumber: false,
    hasSpecialChar: false
})
const requestPasswordReset = forgotPassword?.requestPasswordReset ?? (() => Promise.resolve(false))
const verifyAndResetPassword = forgotPassword?.verifyAndResetPassword ?? (() => Promise.resolve(false))
const resetForgotPasswordForm = forgotPassword?.resetForm ?? (() => {})
const goBackToEmailStep = forgotPassword?.goBackToEmailStep ?? (() => {})

// One ordered candidate list, shared with '/', the catch-all and the 403 page.
// It used to end at '/403', which is not somewhere to land — and the route was
// not even registered, so the user silently ended up on /ai-agents instead.
const getInitialRoute = () => resolveLandingRoute()

// Where to go once a session exists. Shared by password login and the SSO
// return leg, so both honour the Shopify flows and the ?redirect= parameter.
const continueAfterLogin = () => {
    // Check if this is Shopify flow (new managed installation)
    const urlParams = new URLSearchParams(window.location.search)
    const isShopifyFlow = urlParams.get('shopify_flow') === '1'
    const shopId = urlParams.get('shop_id')
    const returnTo = urlParams.get('return_to')

    // A return_to is only ever a page of ours, so the router takes it there
    if (isShopifyFlow && shopId && isInternalPath(returnTo)) {
        router.push(returnTo)
        return
    }
    
    // Check if this is an OLD embedded Shopify login (opened in popup) - for backward compatibility
    const isEmbedded = router.currentRoute.value.query.embedded === 'true'
    const legacyShopId = router.currentRoute.value.query.shop_id as string
    
    if (isEmbedded && legacyShopId && window.opener) {
        // This is a popup for Shopify embedded app (old flow)
        console.log('Login successful in popup, notifying parent window')
        
        // Show success state
        isLoading.value = true
        error.value = ''
        
        // Notify the parent window of successful login
        if (window.opener && !window.opener.closed) {
            window.opener.postMessage(
                { type: 'login_success', shop_id: legacyShopId },
                window.location.origin
            )
            
            // Close the popup after a brief delay to ensure message is sent
            setTimeout(() => {
                window.close()
            }, 300)
        } else {
            // If opener is gone, just close the window
            setTimeout(() => {
                window.close()
            }, 300)
        }
        
        return
    }
   
    // Check for Shopify flow (new simplified flow)
    if (router.currentRoute.value.query.shopify_flow === '1') {
        const shop = router.currentRoute.value.query.shop as string
        const shopId = router.currentRoute.value.query.shop_id as string
        const host = router.currentRoute.value.query.host as string
        const returnTo = router.currentRoute.value.query.return_to as string

        // Redirect to auth complete page
        const query: any = { shop, shop_id: shopId, host }
        if (isInternalPath(returnTo)) {
            query.return_to = returnTo
        }

        router.push({
            path: '/shopify/auth-complete',
            query
        })
        return
    }
   
    // Check if there's a Shopify redirect pending in localStorage (legacy flow)
    const shopifyRedirectData = localStorage.getItem('shopifyRedirect')
    if (shopifyRedirectData) {
        try {
            const redirectInfo = JSON.parse(shopifyRedirectData)
            // Clear the stored redirect
            localStorage.removeItem('shopifyRedirect')
            
            // Build the full URL with all query parameters
            const queryParams = new URLSearchParams()
            for (const [key, value] of Object.entries(redirectInfo)) {
                queryParams.append(key, value as string)
            }
            
            // Redirect to the backend Shopify auth endpoint
            window.location.href = apiPath(`/shopify/auth?${queryParams.toString()}`)
            return // Don't do the normal navigation
        } catch (e) {
            console.error('Failed to parse shopifyRedirect data:', e)
            // Clear invalid data
            localStorage.removeItem('shopifyRedirect')
        }
    }

    // Check for redirect query parameter (internal frontend route)
    const redirectPath = router.currentRoute.value.query.redirect as string
    if (redirectPath) {
        // If it's an internal route, use router.push
        if (isInternalPath(redirectPath)) {
            router.push(redirectPath)
            return
        }
        // Anything else (another site, a mangled path) falls through to the
        // dashboard's landing page rather than being navigated to.
    }

    // Determine initial route based on permissions
    const initialRoute = getInitialRoute()
    router.push(initialRoute)
}

const handleLogin = async () => {
    // Enter in the address field, with the company sign-in offered
    if (companyLeads.value) {
        startCompanySignIn()
        return
    }
    try {
        isLoading.value = true
        error.value = ''
        notice.value = ''
        dismissSignupOffer()
        await authService.login(email.value, password.value)
        trackLogin('email')
        continueAfterLogin()
    } catch (err) {
        console.log(err)
        // authService.login rethrows the backend's detail as a plain Error, so
        // reading only the axios response showed "Login failed" for everything.
        const detail = (err as AxiosError<ErrorResponse>).response?.data?.detail
        error.value = (typeof detail === 'string' && detail) || (err instanceof Error && err.message) || 'Login failed'
        console.error('Login error:', err)
    } finally {
        isLoading.value = false
    }
}

const navigateToSignup = () => {
    // Preserve embedded, shop_id, return_to, redirect query params if present
    const isEmbedded = router.currentRoute.value.query.embedded
    const shopId = router.currentRoute.value.query.shop_id
    const returnTo = router.currentRoute.value.query.return_to
    const shopifyFlow = router.currentRoute.value.query.shopify_flow
    const redirect = router.currentRoute.value.query.redirect

    const query: any = {}

    if (isEmbedded) query.embedded = isEmbedded
    if (shopId) query.shop_id = shopId
    if (returnTo) query.return_to = returnTo
    if (shopifyFlow) query.shopify_flow = shopifyFlow
    if (redirect) query.redirect = redirect

    if (Object.keys(query).length > 0) {
        console.log('Navigating to signup with params:', query)
        router.push({
            path: '/signup',
            query
        })
    } else {
        router.push('/signup')
    }
}

const openForgotPasswordModal = () => {
    resetForgotPasswordForm()
    showForgotPasswordModal.value = true
}

const closeForgotPasswordModal = () => {
    showForgotPasswordModal.value = false
    resetForgotPasswordForm()
}

const handleRequestPasswordReset = async () => {
    await requestPasswordReset()
    // Keep modal open to proceed to step 2
}

const handleVerifyAndResetPassword = async () => {
    const success = await verifyAndResetPassword()
    if (success) {
        // Closing clears the reset form, so keep its address for the sign-in form
        const resetEmail = forgotPasswordEmail.value
        // Leave the success message up a moment, unless they closed it already
        setTimeout(() => {
            if (showForgotPasswordModal.value) closeForgotPasswordModal()
            // Pre-fill, never overwrite what they have typed since
            if (!email.value) email.value = resetEmail
        }, 2000)
    }
}
</script>

<template>
    <div class="auth-page">
        <!-- Left: form panel -->
        <div class="form-panel">
            <div class="auth-shell">
                <!-- Logo mark -->
                <div class="auth-logo">
                    <BrandMark :size="32" />
                    <span class="logo-word brand-wordmark">ChatterMate</span>
                </div>

                <header class="auth-head">
                    <h1 class="auth-title">Welcome back</h1>
                    <p class="auth-sub">Sign in to continue to your dashboard</p>
                    <p v-if="referred" class="signup-callout">
                        New to ChatterMate?
                        <a href="#" @click.prevent="navigateToSignup" class="signup-link">Create a free account</a>
                    </p>
                </header>

                <div class="auth-body" :class="{ 'is-pending': !ssoConfigLoaded }">
                    <div v-if="error" class="auth-error" role="alert">
                        <font-awesome-icon :icon="['fas', 'circle-exclamation']" class="auth-error-icon" aria-hidden="true" />
                        <span>{{ error }}</span>
                    </div>
                    <div v-else-if="notice" class="auth-notice" role="status">
                        <font-awesome-icon :icon="['fas', 'circle-check']" class="auth-error-icon" aria-hidden="true" />
                        <span>{{ notice }}</span>
                    </div>
                    <div v-else-if="noAccount" class="auth-error" role="alert">
                        <font-awesome-icon :icon="['fas', 'circle-exclamation']" class="auth-error-icon" aria-hidden="true" />
                        <span>
                            {{ SSO_NO_ACCOUNT_SIGNUP_MESSAGE }}
                            <a href="#" @click.prevent="navigateToSignup" class="auth-error-link">Sign up</a>
                        </span>
                    </div>

                    <p v-if="ssoCompleting" class="sso-status" role="status">
                        <span class="status-spinner" aria-hidden="true"></span>Completing sign-in…
                    </p>

                    <!-- The company sign-in used last time on this device -->
                    <template v-if="companyFromMemory">
                        <SsoButtons :providers="companyProviders" :loading-key="ssoRedirecting" :disabled="busy" layout="stack" @select="startCompanySignIn" />
                        <button type="button" class="password-toggle" :disabled="busy" @click="forgetCompany">
                            Use another account
                        </button>
                    </template>

                    <!-- SSO-first: the providers lead, the password stays one click away -->
                    <!-- Not for a domain with its own sign-in: the organization chose its directory -->
                    <template v-else-if="ssoFirst && !companyOffer">
                        <SsoButtons :providers="ssoProviders" :loading-key="ssoRedirecting" :disabled="busy" layout="stack" @select="startSso" />
                        <button v-if="!passwordFormOpened" type="button" class="password-toggle" :disabled="busy" @click="openPasswordForm">
                            <font-awesome-icon :icon="['fas', 'envelope']" class="password-toggle-icon" aria-hidden="true" />
                            Sign in with password
                        </button>
                    </template>

                    <div v-if="showPasswordForm && !companyFromMemory" class="password-block" :class="{ 'is-revealed': passwordFormOpened }">
                        <div v-if="ssoFirst && !companyOffer" class="auth-divider" aria-hidden="true"><span>or</span></div>
                        <form @submit.prevent="handleLogin" class="auth-form">
                            <div class="field">
                                <label for="email">Email</label>
                                <input id="email" ref="emailInput" v-model="email" type="email" required placeholder="you@company.com" autocomplete="email" />
                            </div>

                            <!-- The address is on a company sign-in's domain: it replaces the password -->
                            <template v-if="companyLeads">
                                <SsoButtons :providers="companyProviders" :loading-key="ssoRedirecting" :disabled="busy" layout="stack" @select="startCompanySignIn" />
                                <!-- Required: only admins still have a password that works -->
                                <button v-if="companyRequired" type="button" class="password-toggle is-quiet" :disabled="busy" @click="useCompanyPassword">
                                    Admin sign-in
                                </button>
                                <button v-else type="button" class="password-toggle" :disabled="busy" @click="useCompanyPassword">
                                    <font-awesome-icon :icon="['fas', 'envelope']" class="password-toggle-icon" aria-hidden="true" />
                                    Use password instead
                                </button>
                            </template>

                            <div v-else class="field">
                                <div class="field-row">
                                    <label for="password">Password</label>
                                    <a v-if="hasEnterpriseModule" href="#" @click.prevent="openForgotPasswordModal" class="forgot-link">Forgot password?</a>
                                </div>
                                <input id="password" v-model="password" type="password" required placeholder="••••••••" autocomplete="current-password" />
                            </div>

                            <button v-if="!companyLeads" type="submit" class="auth-submit" :disabled="busy">
                                <span v-if="isLoading">{{ router.currentRoute.value.query.embedded === 'true' ? 'Connecting…' : 'Signing in…' }}</span>
                                <span v-else>Sign In</span>
                            </button>
                            <button v-if="companyOffer && !companyLeads" type="button" class="password-toggle is-quiet" :disabled="busy" @click="backToCompanySignIn">
                                Use {{ companyOffer.label }} instead
                            </button>
                        </form>
                    </div>

                    <!-- Password-first: the providers follow the form -->
                    <template v-if="ssoAvailable && !ssoFirst && !companyOffer">
                        <div class="auth-divider" aria-hidden="true"><span>or</span></div>
                        <SsoButtons :providers="ssoProviders" :loading-key="ssoRedirecting" :disabled="busy" layout="row" @select="startSso" />
                    </template>
                </div>

                <p v-if="hasEnterpriseModule && !referred" class="signup-prompt">
                    Don't have an account?
                    <a href="#" @click.prevent="navigateToSignup" class="signup-link">Sign up</a>
                </p>

                <div class="install-hint-slot">
                    <InstallPrompt />
                </div>
            </div>
        </div>

        <!-- Right: brand panel with aurora -->
        <div class="brand-panel">
            <div class="aurora-blob blob-lime"></div>
            <div class="aurora-blob blob-purple"></div>
            <div class="aurora-blob blob-teal"></div>

            <div class="brand-copy">
                <!-- Siri orb -->
                <div class="orb">
                    <div class="orb-glow"></div>
                    <div class="orb-gradient"></div>
                    <div class="orb-core"></div>
                    <div class="orb-ring"></div>
                </div>

                <div class="brand-badge">
                    <span class="badge-dot"></span>
                    open source · MCP-native
                </div>

                <h2>Support that <em>learns itself.</em></h2>
                <p class="brand-lede">Reads your knowledge base, answers in any chat design, hands off to humans, and even answers other AI agents over open MCP.</p>

                <ul class="feature-list">
                    <li><span class="check">✓</span> Auto-learning knowledge base — drop a PDF or URL</li>
                    <li><span class="check">✓</span> Human handoff with full context</li>
                    <li><span class="check">✓</span> Self-host or cloud — bring your own models</li>
                </ul>
            </div>
        </div>

        <!-- Forgot Password Modal - only show if enterprise module is available -->
        <div v-if="hasEnterpriseModule && showForgotPasswordModal" class="modal-overlay">
            <div class="modal-content">
                <div class="modal-header">
                    <h2>{{ forgotPasswordStep === 1 ? 'Reset Password' : 'Verify & Reset' }}</h2>
                    <button class="close-btn" @click="closeForgotPasswordModal" aria-label="Close">×</button>
                </div>

                <div class="modal-body">
                    <!-- Step 1: Request OTP -->
                    <div v-if="forgotPasswordStep === 1" class="forgot-password-step">
                        <p class="step-description">Enter your email address and we'll send you a verification code to reset your password.</p>
                        
                        <div class="form-group">
                            <label for="forgot-email">Email Address</label>
                            <div class="input-wrapper">
                                <input 
                                    id="forgot-email" 
                                    v-model="forgotPasswordEmail" 
                                    type="email" 
                                    required 
                                    placeholder="Enter your email"
                                    :disabled="isForgotPasswordLoading"
                                />
                            </div>
                        </div>

                        <div v-if="forgotPasswordError" class="error-message" role="alert">
                            {{ forgotPasswordError }}
                        </div>

                        <div v-if="forgotPasswordSuccess" class="success-message" role="status">
                            {{ forgotPasswordSuccess }}
                        </div>

                        <button 
                            class="modal-submit-btn" 
                            @click="handleRequestPasswordReset"
                            :disabled="isForgotPasswordLoading || !forgotPasswordEmail"
                        >
                            {{ isForgotPasswordLoading ? 'Sending...' : 'Send Verification Code' }}
                        </button>
                    </div>

                    <!-- Step 2: Verify OTP and Reset Password -->
                    <div v-if="forgotPasswordStep === 2" class="forgot-password-step">
                        <p class="step-description">Enter the verification code sent to your email and your new password.</p>
                        
                        <div class="form-group">
                            <label for="forgot-otp">Verification Code</label>
                            <div class="input-wrapper">
                                <input 
                                    id="forgot-otp" 
                                    v-model="forgotPasswordOtp" 
                                    type="text" 
                                    required 
                                    placeholder="Enter 6-digit code"
                                    maxlength="6"
                                    :disabled="isForgotPasswordLoading"
                                />
                            </div>
                        </div>

                        <div class="form-group">
                            <label for="new-password">New Password</label>
                            <div class="input-wrapper">
                                <input 
                                    id="new-password" 
                                    v-model="newPassword" 
                                    type="password" 
                                    required 
                                    placeholder="Enter new password"
                                    :disabled="isForgotPasswordLoading"
                                />
                            </div>
                            <div class="password-requirements">
                                <p class="requirements-title">Password must include:</p>
                                <ul>
                                    <li :class="{ valid: passwordValidation.hasMinLength }">At least 8 characters</li>
                                    <li :class="{ valid: passwordValidation.hasUpperCase }">Contains an uppercase letter</li>
                                    <li :class="{ valid: passwordValidation.hasLowerCase }">Contains a lowercase letter</li>
                                    <li :class="{ valid: passwordValidation.hasNumber }">Contains a number</li>
                                    <li :class="{ valid: passwordValidation.hasSpecialChar }">Contains a special character (!@#$%^&*)</li>
                                </ul>
                            </div>
                        </div>

                        <div class="form-group">
                            <label for="confirm-password">Confirm Password</label>
                            <div class="input-wrapper">
                                <input 
                                    id="confirm-password" 
                                    v-model="confirmPassword" 
                                    type="password" 
                                    required 
                                    placeholder="Confirm new password"
                                    :disabled="isForgotPasswordLoading"
                                />
                            </div>
                        </div>

                        <div v-if="forgotPasswordError" class="error-message" role="alert">
                            {{ forgotPasswordError }}
                        </div>

                        <div v-if="forgotPasswordSuccess" class="success-message" role="status">
                            {{ forgotPasswordSuccess }}
                        </div>

                        <div class="modal-actions">
                            <button 
                                class="modal-back-btn" 
                                @click="goBackToEmailStep"
                                :disabled="isForgotPasswordLoading"
                            >
                                Back
                            </button>
                            <button 
                                class="modal-submit-btn" 
                                @click="handleVerifyAndResetPassword"
                                :disabled="isForgotPasswordLoading || !forgotPasswordOtp || !newPassword || !confirmPassword"
                            >
                                {{ isForgotPasswordLoading ? 'Resetting...' : 'Reset Password' }}
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
/* Auth page is always dark — do not inherit app theme */
.auth-page {
    min-height: 100vh;
    display: grid;
    grid-template-columns: 1.02fr .98fr;
    background: var(--bg);
    color: var(--text);
    font-family: var(--font-sans);
}

/* ── Form panel ── */
.form-panel {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: var(--space-2xl) var(--space-xl);
    background: var(--bg);
    min-height: 100vh;
    min-height: 100dvh;
}

/* One centred column; margin-block auto centres it vertically without ever
   clipping the top when it is taller than the screen. */
.auth-shell {
    width: 100%;
    max-width: 400px;
    margin-block: auto;
    display: flex;
    flex-direction: column;
}

/* Install hint (design: dashed card under the form) — mobile only */
.install-hint-slot {
    display: none;
    margin-top: var(--space-lg);
    padding-bottom: var(--safe-bottom);
}

@media (max-width: 768px) {
    .install-hint-slot {
        display: block;
    }
}

.auth-logo {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: var(--space-2xl);
}

.logo-word {
    font-size: 18px;
    color: var(--text);
}

.auth-head {
    margin-bottom: var(--space-xl);
}

.auth-title {
    font-family: var(--font-display);
    font-size: var(--text-4xl);
    font-weight: 700;
    letter-spacing: -0.03em;
    color: var(--text);
    margin: 0 0 var(--space-sm);
    line-height: 1.1;
}

.auth-sub {
    color: var(--muted);
    font-size: 15px;
    line-height: 1.5;
    margin: 0;
}

/* Everything between the heading and the footer, on one rhythm. */
.auth-body {
    display: flex;
    flex-direction: column;
    gap: var(--space-lg);
}

/* Until /sso/config answers the page can't tell which way it leads: keep the
   controls' space but not their look, so neither layout flashes first. */
.auth-body.is-pending > :not(.auth-error):not(.auth-notice):not(.sso-status) {
    visibility: hidden;
}

.auth-error,
.auth-notice {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    color: var(--c-coral);
    background: var(--coral-bg);
    border: 1px solid var(--coral-border);
    border-radius: var(--radius-chip);
    padding: 12px 14px;
    font-size: 13.5px;
    line-height: 1.45;
}

/* Good news, like a directory admin's approval: the error's shape in teal */
.auth-notice {
    color: var(--c-teal);
    background: var(--teal-bg);
    border-color: var(--teal-border);
}

.auth-error-icon {
    flex: none;
    width: 14px;
    height: 14px;
    margin-top: 2px;
}

.auth-error-link {
    color: inherit;
    font-weight: 600;
    text-decoration: underline;
    text-underline-offset: 2px;
    border-radius: 4px;
}
.auth-error-link:focus-visible {
    outline: 2px solid currentColor;
    outline-offset: 2px;
}

/* For a visitor a tagged link brought: signup first, the sign-in form below. */
.signup-callout {
    margin: var(--space-lg) 0 0;
    padding: 12px 14px;
    border: 1px solid var(--accent-border);
    background: var(--accent-bg-06);
    border-radius: var(--radius-chip);
    font-size: 14px;
    line-height: 1.45;
    color: var(--text);
}

.sso-status {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    color: var(--muted);
    font-size: 13.5px;
    margin: 0;
}

.status-spinner {
    width: 14px;
    height: 14px;
    flex: none;
    border-radius: 50%;
    border: 2px solid var(--o20);
    border-top-color: var(--accent-ink);
    animation: cm-spin 0.7s linear infinite;
}

/* SSO-first: the quieter way in, under the providers. */
.password-toggle {
    align-self: center;
    display: inline-flex;
    align-items: center;
    gap: var(--space-sm);
    margin-top: calc(var(--space-sm) - var(--space-lg));
    padding: 10px 14px;
    background: none;
    border: none;
    border-radius: var(--radius-btn);
    font-family: var(--font-sans);
    font-size: 14px;
    font-weight: var(--font-weight-medium);
    color: var(--text3);
    cursor: pointer;
    transition: background var(--transition-fast), color var(--transition-fast);
}
.password-toggle-icon {
    width: 14px;
    height: 14px;
    color: var(--muted);
}
.password-toggle:hover:not(:disabled) {
    background: var(--o05);
    color: var(--text);
}
.password-toggle:focus-visible {
    outline: 2px solid var(--accent-ink);
    outline-offset: 2px;
}
.password-toggle:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}
/* The way in that few people need on a company sign-in's domain: it stays out of the way. */
.password-toggle.is-quiet {
    padding: 6px 10px;
    font-size: 13px;
    font-weight: var(--font-weight-normal);
    color: var(--muted);
}

.password-block {
    display: flex;
    flex-direction: column;
    gap: var(--space-lg);
}

/* The password form slides in when it is opened from the SSO-first page. */
.password-block.is-revealed {
    animation: reveal-in var(--transition-normal) both;
}
@keyframes reveal-in {
    from { opacity: 0; transform: translateY(-6px); }
}

/* Form */
.auth-form {
    display: flex;
    flex-direction: column;
    gap: var(--space-md);
}

.field {
    display: flex;
    flex-direction: column;
    gap: var(--space-sm);
}

.field-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: var(--space-md);
}

.field label {
    font-size: 13.5px;
    font-weight: 500;
    color: var(--text3);
}

.field input {
    width: 100%;
    min-height: 48px;
    padding: 0 16px;
    background: var(--o04);
    border: 1px solid var(--o12);
    border-radius: var(--radius-input);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 15px;
    transition: border-color 0.18s, box-shadow 0.18s;
}

.field input::placeholder { color: var(--faint); }

.field input:focus {
    outline: none;
    border-color: var(--accent-ink);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent-ink) 15%, transparent);
}

.field input:-webkit-autofill,
.field input:-webkit-autofill:hover,
.field input:-webkit-autofill:focus {
    -webkit-box-shadow: 0 0 0 1000px var(--bg2) inset !important;
    -webkit-text-fill-color: var(--text) !important;
    caret-color: var(--text);
    border: 1px solid var(--o12) !important;
    transition: background-color 9999s ease-in-out 0s;
}

.forgot-link {
    font-size: 13px;
    color: var(--accent-ink);
    text-decoration: none;
    border-radius: 4px;
}
.forgot-link:hover { text-decoration: underline; }
.forgot-link:focus-visible {
    outline: 2px solid var(--accent-ink);
    outline-offset: 2px;
}

.auth-submit {
    width: 100%;
    min-height: 48px;
    margin-top: var(--space-sm);
    padding: 0 16px;
    background: var(--accent-solid);
    color: var(--on-accent-solid);
    border: none;
    border-radius: var(--radius-input);
    font-family: var(--font-sans);
    font-weight: 600;
    font-size: 15px;
    cursor: pointer;
    transition: opacity 0.18s;
}

.auth-submit:hover:not(:disabled) { opacity: 0.88; }
.auth-submit:focus-visible {
    outline: 2px solid var(--accent-ink);
    outline-offset: 2px;
}
.auth-submit:disabled { opacity: 0.45; cursor: not-allowed; }

.auth-divider {
    display: flex;
    align-items: center;
    gap: var(--space-md);
    color: var(--muted2);
    font-size: 13px;
}
.auth-divider::before,
.auth-divider::after {
    content: '';
    flex: 1;
    height: 1px;
    background: var(--o10);
}

.signup-prompt {
    margin: var(--space-xl) 0 0;
    padding-top: var(--space-lg);
    border-top: 1px solid var(--o08);
    text-align: center;
    font-size: 14px;
    color: var(--muted2);
}

.signup-link {
    color: var(--accent-ink);
    text-decoration: none;
    font-weight: 500;
    border-radius: 4px;
}
.signup-link:hover { text-decoration: underline; }
.signup-link:focus-visible {
    outline: 2px solid var(--accent-ink);
    outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
    .password-block.is-revealed { animation: none; }
    .status-spinner { animation-duration: 2s; }
}

/* ── Brand panel ── */
.brand-panel {
    position: relative;
    background: linear-gradient(160deg, var(--bg-elevated), var(--bg-deep));
    overflow: hidden;
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: 56px 6vw;
    min-height: 100vh;
    border-left: 1px solid var(--o06);
}

/* Aurora blobs */
.aurora-blob {
    position: absolute;
    border-radius: 50%;
    filter: blur(80px);
    animation: cm-aurora 14s ease-in-out infinite;
}

.blob-lime {
    width: 420px;
    height: 420px;
    background: radial-gradient(circle, color-mix(in srgb, var(--accent-solid) 32%, transparent), color-mix(in srgb, var(--accent-solid) 6%, transparent));
    top: -80px;
    right: -60px;
    animation-duration: 16s;
}

.blob-purple {
    width: 360px;
    height: 360px;
    background: radial-gradient(circle, color-mix(in srgb, var(--c-purple) 28%, transparent), color-mix(in srgb, var(--c-purple) 4%, transparent));
    top: 20%;
    left: -80px;
    animation-duration: 20s;
    animation-delay: -5s;
}

.blob-teal {
    width: 300px;
    height: 300px;
    background: radial-gradient(circle, color-mix(in srgb, var(--c-teal) 22%, transparent), color-mix(in srgb, var(--c-teal) 3%, transparent));
    bottom: 15%;
    right: 10%;
    animation-duration: 18s;
    animation-delay: -9s;
}

/* Brand copy */
.brand-copy {
    position: relative;
    z-index: 1;
    max-width: 460px;
}

/* Siri orb */
.orb {
    position: relative;
    width: 120px;
    height: 120px;
    margin-bottom: 38px;
    animation: cm-float 7s ease-in-out infinite;
}

.orb-glow {
    position: absolute;
    inset: -36px;
    border-radius: 50%;
    background: radial-gradient(circle, color-mix(in srgb, var(--accent-solid) 20%, transparent), transparent 70%);
    filter: blur(10px);
}

.orb-gradient {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    background: conic-gradient(from 0deg, var(--accent-solid), var(--c-purple), var(--c-teal), var(--c-coral), var(--accent-solid));
    filter: blur(6px);
    animation: cm-spin 6s linear infinite;
}

.orb-core {
    position: absolute;
    inset: 24px;
    border-radius: 50%;
    background: radial-gradient(circle at 40% 35%, color-mix(in srgb, var(--text) 92%, transparent), color-mix(in srgb, var(--text) 12%, transparent) 55%, transparent 72%);
    animation: cm-pulse 2.6s ease-in-out infinite;
}

.orb-ring {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    box-shadow: inset 0 0 26px color-mix(in srgb, var(--bg-deep) 55%, transparent);
}

/* Badge pill */
.brand-badge {
    display: inline-flex;
    align-items: center;
    gap: 9px;
    padding: 7px 14px;
    border: 1px solid var(--o12);
    border-radius: 999px;
    background: var(--o03);
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--text3);
    margin-bottom: 26px;
}

.badge-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--accent-solid);
    box-shadow: 0 0 10px var(--accent-ink);
    animation: cm-pulse 2.6s ease-in-out infinite;
}

.brand-copy h2 {
    font-family: var(--font-display);
    font-size: 42px;
    font-weight: 700;
    letter-spacing: -0.03em;
    color: var(--text);
    line-height: 1.06;
    margin: 0 0 18px;
}

.brand-copy h2 em {
    font-style: normal;
    color: var(--accent-ink);
}

.brand-lede {
    font-size: 17px;
    line-height: 1.6;
    color: var(--muted);
    margin: 0 0 30px;
}

.feature-list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 14px;
}

.feature-list li {
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 15px;
    color: var(--text3);
}

.check {
    color: var(--accent-ink);
    font-weight: 700;
    font-size: 14px;
}

/* ── Responsive ── */
@media (max-width: 1024px) {
    .auth-page { grid-template-columns: 1fr; }
    .brand-panel { display: none; }
}

@media (max-width: 600px) {
    .form-panel { padding: var(--space-xl) 20px; }
    .auth-logo { margin-bottom: var(--space-xl); }
    .auth-head { margin-bottom: var(--space-lg); }
    .auth-title { font-size: var(--text-3xl); }
}

/* Modal Overlay */
.modal-overlay {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: rgba(5,6,9,.7);
    backdrop-filter: blur(4px);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
    padding: 1rem;
}

.modal-content {
    background: var(--surface);
    border: 1px solid var(--o10);
    border-radius: 20px;
    width: 100%;
    max-width: 500px;
    max-height: 90vh;
    overflow-y: auto;
    box-shadow: 0 20px 50px rgba(0,0,0,.5);
}

.modal-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 1.5rem;
    border-bottom: 1px solid var(--o08);
}

.modal-header h2 {
    font-family: var(--font-display);
    font-size: 1.25rem;
    font-weight: 600;
    margin: 0;
    color: var(--text);
}

.close-btn {
    background: none;
    border: 1px solid var(--o12);
    border-radius: 8px;
    font-size: 1.5rem;
    color: var(--muted2);
    cursor: pointer;
    width: 32px;
    height: 32px;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: 0.18s;
}

.close-btn:hover {
    background: var(--o06);
    color: var(--text);
}

.modal-body {
    padding: 1.5rem;
}

.forgot-password-step {
    display: flex;
    flex-direction: column;
    gap: 1.25rem;
}

.step-description {
    color: var(--muted);
    margin: 0;
    line-height: 1.5;
    font-size: 14px;
}

.success-message {
    color: #0f9d6e;
    text-align: center;
    padding: 0.75rem;
    background: rgba(15,157,110,.1);
    border-radius: 10px;
    font-size: 0.875rem;
    margin: 0;
}

/* Password requirements styling matching signup */
.password-requirements {
    margin-top: 0.5rem;
}

.password-requirements .requirements-title {
    margin: 0 0 0.25rem 0;
    font-size: 0.75rem;
    color: var(--muted2);
}

.password-requirements ul {
    margin: 0;
    padding-left: 1rem;
}

.password-requirements li {
    font-size: 0.8125rem;
    color: var(--muted);
    margin: 0.125rem 0;
}

.password-requirements li.valid {
    color: var(--success-color, #10b981);
}

/* Modal uses the same dark form-field style as the auth form */
.form-group { margin-bottom: 0; }

.form-group label {
    display: block;
    margin-bottom: 9px;
    font-size: 13.5px;
    font-weight: 500;
    color: var(--text3);
}

.input-wrapper input {
    width: 100%;
    padding: 13px 15px;
    background: var(--o04);
    border: 1px solid var(--o12);
    border-radius: 12px;
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 14px;
    transition: border-color 0.18s, box-shadow 0.18s;
}

.input-wrapper input::placeholder { color: var(--faint); }
.input-wrapper input:focus {
    outline: none;
    border-color: var(--accent-ink);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent-ink) 15%, transparent);
}
.input-wrapper input:disabled { opacity: 0.5; cursor: not-allowed; }

.error-message {
    color: var(--c-coral);
    background: color-mix(in srgb, var(--c-coral) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--c-coral) 20%, transparent);
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13.5px;
}

.modal-submit-btn {
    width: 100%;
    padding: 13px;
    background: var(--accent-solid);
    color: var(--on-accent-solid);
    border: none;
    border-radius: 12px;
    font-family: var(--font-sans);
    font-weight: 600;
    font-size: 15px;
    cursor: pointer;
    transition: opacity 0.18s;
}

.modal-submit-btn:hover:not(:disabled) { opacity: 0.88; }
.modal-submit-btn:disabled { opacity: 0.45; cursor: not-allowed; }

.modal-actions {
    display: flex;
    gap: 1rem;
    margin-top: 1rem;
}

.modal-back-btn {
    flex: 1;
    padding: 13px;
    background: var(--o06);
    color: var(--text3);
    border: 1px solid var(--o12);
    border-radius: 12px;
    font-family: var(--font-sans);
    font-weight: 600;
    font-size: 15px;
    cursor: pointer;
    transition: 0.18s;
}

.modal-back-btn:hover:not(:disabled) {
    background: var(--o10);
    color: var(--text);
}

.modal-back-btn:disabled { opacity: 0.5; cursor: not-allowed; }

@media (max-width: 640px) {
    .modal-content { max-width: 100%; margin: 1rem; }
    .modal-header, .modal-body { padding: 1rem; }
}
</style>