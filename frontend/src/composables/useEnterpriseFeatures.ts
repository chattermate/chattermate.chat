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

import { ref, readonly, defineComponent, defineAsyncComponent, h } from 'vue'
import type { Component } from 'vue'
import type { LocationQuery } from 'vue-router'

// Create a proper Vue component for the fallback
const NotAvailableComponent = defineComponent({
  name: 'NotAvailable',
  setup() {
    return () => h('div', 'Feature not available in open source version')
  },
})

// Check for enterprise module
const enterpriseModules = import.meta.glob([
  '/src/modules/enterprise/views/SignupView.vue',
  '/src/modules/enterprise/composables/useSubscriptionStore.ts',
  '/src/modules/enterprise/router/guards/subscription.ts',
])
const hasEnterpriseModule = Object.keys(enterpriseModules).length > 0

interface Plan {
  type: string
  name: string
  [key: string]: any
}

interface SubscriptionPlan {
  plan: Plan
  message_count?: number
  message_limit?: number
  [key: string]: any
}

interface SubscriptionStore {
  currentPlan: SubscriptionPlan | null
  isLoadingPlan: boolean
  isInTrial: boolean
  trialDaysLeft: number
  fetchCurrentPlan: () => Promise<void>
  /** The plan catalog, once fetched (absent in the open-source build). */
  availablePlans?: readonly Plan[]
  fetchPlans?: () => Promise<void>
}

interface SubscriptionGuard {
  subscriptionGuard: (to: any, from: any, next: any) => void
}

export type EnterpriseModule = {
  default?: Component
  subscriptionStore?: SubscriptionStore
  subscriptionGuard?: (to: any, from: any, next: any) => void
  initShopifyApp?: () => any
  getSessionToken?: (app: any) => Promise<string>
  forgetSessionToken?: () => void
  useShopifyIntegration?: (agentId: string) => any
  setupService?: { getProgress: () => Promise<{ step: string; agent_id: string | null; widget_id: string | null }> }
  /** A widget language's words for the customization preview (unknown: the widget checks them). */
  previewPack?: (code: string) => Promise<unknown>
  wordpressSites?: { connectToken: (widgetId: string, siteUrl: string, returnUrl: string) => Promise<string> }
  captureSignupAttribution?: (query: LocationQuery) => void
  /** Back to the live workspace the session was switched from; false when it can't. */
  leaveLinkedSession?: () => Promise<boolean>
}

// Create a mapping of module paths to their direct imports
// These should be used with dynamic import() directly, not with glob
const moduleImports = {
  signupView: '/src/modules/enterprise/views/SignupView.vue',
  subscriptionView: '/src/modules/enterprise/views/SubscriptionView.vue',
  billingSetupView: '/src/modules/enterprise/views/BillingSetupView.vue',
  subscriptionStore: '/src/modules/enterprise/composables/useSubscriptionStore.ts',
  subscriptionGuard: '/src/modules/enterprise/router/guards/subscription.ts',
  // Explore is retired (its route is commented out in router/index.ts)
  // exploreView: '/src/modules/enterprise/views/ExploreView.vue',
  shopifySessionTokenBounce: '/src/modules/enterprise/views/ShopifySessionTokenBouncePage.vue',
  shopifyConnect: '/src/modules/enterprise/views/ShopifyConnectAccountView.vue',
  shopifyAuthComplete: '/src/modules/enterprise/views/ShopifyAuthCompleteView.vue',
  shopifyAgentSelection: '/src/modules/enterprise/views/ShopifyAgentSelectionView.vue',
  shopifyAgentManagement: '/src/modules/enterprise/views/ShopifyAgentManagementView.vue',
  shopifyInbox: '/src/modules/enterprise/views/ShopifyInboxView.vue',
  shopifyPricing: '/src/modules/enterprise/views/ShopifyPricingView.vue',
  shopifyCustomize: '/src/modules/enterprise/views/ShopifyCustomizeView.vue',
  // Back-in-stock alerts by email (the app's Automations page)
  shopifyAutomations: '/src/modules/enterprise/views/ShopifyAutomationsView.vue',
  shopifyAppBridge: '/src/modules/enterprise/plugins/shopifyAppBridge.ts',
  shopifyAppBridgeUtilities: '/src/modules/enterprise/plugins/shopifyAppBridgeUtilities.ts',
  shopifyIntegration: '/src/modules/enterprise/composables/useShopifyIntegration.ts',
  // Promo offer surfaces (render nothing in the open-source build)
  promoSurfaces: '/src/modules/enterprise/components/promo/PromoSurfaces.vue',
  promoHeaderPill: '/src/modules/enterprise/components/promo/PromoHeaderPill.vue',
  // The live/test workspace switch in the header, and the strip on every page
  // inside a test workspace (nothing in open source)
  testWorkspaceToggle: '/src/modules/enterprise/components/testWorkspace/TestWorkspaceToggle.vue',
  testWorkspaceStrip: '/src/modules/enterprise/components/testWorkspace/TestWorkspaceStrip.vue',
  // Copying an agent between live and the sandbox, from its menu (nothing in open source)
  agentCopyMenuItem: '/src/modules/enterprise/components/testWorkspace/AgentCopyMenuItem.vue',
  agentCopyDialog: '/src/modules/enterprise/components/testWorkspace/AgentCopyDialog.vue',
  // Back to the live workspace when a test workspace's session ends (none in open source)
  testWorkspaceExit: '/src/modules/enterprise/utils/testWorkspaceExit.ts',
  workspaceSwitchView: '/src/modules/enterprise/views/WorkspaceSwitchView.vue',
  // Plan / trial card in the sidebar footer (renders nothing in open source)
  sidebarPlanCard: '/src/modules/enterprise/components/plan/SidebarPlanCard.vue',
  promoUsageCard: '/src/modules/enterprise/components/promo/PromoUsageCard.vue',
  promoGateNotice: '/src/modules/enterprise/components/promo/PromoGateNotice.vue',
  promoLimitToast: '/src/modules/enterprise/components/promo/PromoLimitToast.vue',
  // Connected channels on a plan without them: AI paused, inbox still on
  channelsPausedNotice: '/src/modules/enterprise/components/promo/ChannelsPausedNotice.vue',
  // Help button for the hosted support chat (renders nothing in open source)
  supportChatButton: '/src/modules/enterprise/components/support/SupportChatButton.vue',
  // "Contact us" to sales where a plan limit is reached (empty in OSS)
  contactUsLink: '/src/modules/enterprise/components/support/ContactUsLink.vue',
  // External apps driving channel conversations (settings page)
  appIntegrationsView: '/src/modules/enterprise/views/AppIntegrationsView.vue',
  // Personal access tokens for the CLI and API (settings page)
  accessTokensView: '/src/modules/enterprise/views/AccessTokensView.vue',
  // Setup progress: the "Finish setup" bar, where the widget is live, and the
  // server-side step the wizard resumes at (nothing / null in open source)
  setupProgressBar: '/src/modules/enterprise/components/setup/SetupProgressBar.vue',
  widgetInstallStatus: '/src/modules/enterprise/components/setup/WidgetInstallStatus.vue',
  // "Set this up from your AI coding tool" on the wizard's Create step (nothing in open source)
  aiToolSetupNudge: '/src/modules/enterprise/components/setup/AiToolSetupNudge.vue',
  setupService: '/src/modules/enterprise/utils/setupService.ts',
  // The setup assistant docked beside the onboarding wizard (nothing in open source)
  setupAssistant: '/src/modules/enterprise/components/setup/SetupAssistantDock.vue',
  // The inbox's paid tools (nothing in open source): Snooze in the thread's
  // header and its notice above the messages, saved replies and Improve in the
  // composer (they reach the draft through COMPOSER_HANDLE), and Refresh and
  // the AI-drafted article on the handover summary
  inboxThreadTools: '/src/modules/enterprise/components/inbox/InboxThreadTools.vue',
  inboxThreadNotice: '/src/modules/enterprise/components/inbox/InboxThreadNotice.vue',
  inboxComposerTools: '/src/modules/enterprise/components/inbox/InboxComposerTools.vue',
  inboxSummaryTools: '/src/modules/enterprise/components/inbox/InboxSummaryTools.vue',
  // The details panel's additions (nothing in open source): the customer's
  // history beside their contact facts; Shopify orders and previous conversations
  inboxCustomerFacts: '/src/modules/enterprise/components/inbox/InboxCustomerFacts.vue',
  inboxDetailsSections: '/src/modules/enterprise/components/inbox/InboxDetailsSections.vue',
  // Saved views in the inbox's views pane (nothing in open source): the loader
  // that hands them to the list, each one's menu, and "New view"
  inboxSavedViews: '/src/modules/enterprise/components/inbox/InboxSavedViews.ts',
  inboxSavedViewMenu: '/src/modules/enterprise/components/inbox/InboxSavedViewMenu.vue',
  inboxNewView: '/src/modules/enterprise/components/inbox/InboxNewView.vue',
  // Export in the inbox list's header (nothing in open source)
  inboxExport: '/src/modules/enterprise/components/inbox/InboxExport.vue',
  // Pictures and videos an answer showed from its source page, and an attached
  // file played in place (nothing in open source: the file's link is there)
  inboxAnswerMedia: '/src/modules/enterprise/components/inbox/InboxAnswerMedia.vue',
  attachmentPlayer: '/src/modules/enterprise/components/media/AttachmentPlayer.vue',
  // More to insert in a help article (nothing in open source)
  articleInsertTools: '/src/modules/enterprise/components/faq/ArticleInsertTools.vue',
  // The team's saved replies (settings page)
  savedRepliesView: '/src/modules/enterprise/views/SavedRepliesView.vue',
  // WordPress connect: teach the agent the site through the plugin (nothing in open source)
  wordpressLearnOption: '/src/modules/enterprise/components/wordpress/WordPressLearnOption.vue',
  wordpressSites: '/src/modules/enterprise/utils/wordpressSites.ts',
  // The WordPress site connected to an agent's widget, with Disconnect (agent Integrations tab)
  agentWordPressSite: '/src/modules/enterprise/components/wordpress/AgentWordPressSite.vue',
  // The widget's language: its section on the customization screen, and the
  // words the preview shows in it (nothing in open source: the widget is English)
  widgetLanguageSection: '/src/modules/enterprise/components/agent/WidgetLanguageSection.vue',
  widgetLanguagePacks: '/src/modules/enterprise/utils/widgetLanguagePacks.ts',
  // The widget header's menu: its section on the customization screen (nothing in open source)
  headerMenuSection: '/src/modules/enterprise/components/agent/HeaderMenuSection.vue',
  // What the agent may do to a customer's store order (nothing in open source)
  agentOrderActions: '/src/modules/enterprise/components/agent/AgentOrderActions.vue',
  // The agent's Ticket form tab: the form visitors report an issue with (nothing in open source)
  agentTicketForm: '/src/modules/enterprise/components/ticketForm/TicketFormTab.vue',
  // The agent's "Remember returning customers" switch (nothing in open source)
  agentCustomerMemory: '/src/modules/enterprise/components/agent/AgentCustomerMemory.vue',
  // The agent's Live sessions tab: its button and its panel (nothing in open source)
  agentLiveSessionsTab: '/src/modules/enterprise/components/agent/AgentLiveSessionsTab.vue',
  agentLiveSessionsPanel: '/src/modules/enterprise/components/agent/AgentLiveSessionsPanel.vue',
  // A WhatsApp number that stays in the owner's WhatsApp Business app (nothing
  // in open source): choosing it while connecting, and how it works once connected
  whatsappPhoneAppSignup: '/src/modules/enterprise/components/whatsapp/WhatsAppPhoneAppSignup.vue',
  whatsappPhoneAppSettings: '/src/modules/enterprise/components/whatsapp/WhatsAppPhoneAppSettings.vue',
  // Who may read the public help center beyond "anyone", in its settings (nothing in open source)
  helpCenterAccess: '/src/modules/enterprise/components/helpCenter/HelpCenterAccess.vue',
  // The ticket page's additions (nothing in open source; see types/ticketPage.ts):
  // the loader that hands the page its state, and one part per place on the page
  ticketExtras: '/src/modules/enterprise/components/tickets/TicketExtras.ts',
  ticketNumbers: '/src/modules/enterprise/components/tickets/TicketNumbers.vue',
  ticketNotice: '/src/modules/enterprise/components/tickets/TicketMergedNotice.vue',
  ticketMerge: '/src/modules/enterprise/components/tickets/TicketMerge.vue',
  ticketDescription: '/src/modules/enterprise/components/tickets/TicketFormattedText.vue',
  ticketSolution: '/src/modules/enterprise/components/tickets/TicketSolution.vue',
  ticketAnswer: '/src/modules/enterprise/components/tickets/TicketAnswer.vue',
  ticketSideCards: '/src/modules/enterprise/components/tickets/TicketSideCards.vue',
  // Signing the team in with the organization's own directory, on the
  // organization settings page (nothing in open source)
  companySignIn: '/src/modules/enterprise/components/organization/CompanySignIn.vue',
  // More cards on Settings → Integrations (none in open source): a component that
  // emits them (`update`, IntegrationCard[]) and renders the dialogs they open
  integrationCards: '/src/modules/enterprise/components/teamviewer/TeamViewerIntegration.vue',
  // Which emails the user gets, on their settings page (nothing in open source)
  userEmailSettings: '/src/modules/enterprise/components/user/UserEmailSettings.vue',
  // Counts a dashboard visit that came from one of our emails (nothing in open source)
  emailClickReporter: '/src/modules/enterprise/components/email/EmailClickReporter.vue',
}

/** Renders nothing: the open-source stand-in for an enterprise-only surface. */
const EmptyComponent = defineComponent({ name: 'EnterpriseEmpty', setup: () => () => null })

// One glob for the whole module (a literal object per evaluation otherwise),
// and one async-component definition per path for the life of the app.
const allEnterpriseModules = import.meta.glob<EnterpriseModule>([
  '/src/modules/enterprise/**/*.vue',
  '/src/modules/enterprise/**/*.ts',
  // Tests live in the enterprise repo too; they are not part of the app bundle.
  '!/src/modules/enterprise/e2e/**',
  '!/src/modules/enterprise/__tests__/**',
])
const asyncComponents = new Map<string, Component>()

// Default subscription state
const defaultSubscriptionState: SubscriptionStore = {
  currentPlan: null,
  isLoadingPlan: false,
  isInTrial: false,
  trialDaysLeft: 0,
  fetchCurrentPlan: () => Promise.resolve(),
}

export const useEnterpriseFeatures = () => {
  const subscriptionStore = ref<SubscriptionStore>(defaultSubscriptionState)

  const modules = allEnterpriseModules

  // Check if any enterprise modules exist
  const hasEnterpriseModule = Object.keys(modules).length > 0

  const loadModule = async (modulePath: string): Promise<EnterpriseModule | null> => {
    if (!hasEnterpriseModule) {
      return null
    }

    try {
      if (modules[modulePath]) {
        const module = await modules[modulePath]()
        return module
      }
      return null
    } catch (error) {
      console.warn(`Failed to load enterprise module: ${modulePath}`, error)
      return null
    }
  }

  /**
   * An enterprise component as an async component, or an empty one when the
   * module is absent - so open-source templates can mount promo surfaces
   * unconditionally without importing enterprise code.
   */
  const enterpriseComponent = (modulePath: string): Component => {
    if (!hasEnterpriseModule || !modules[modulePath]) return EmptyComponent
    let component = asyncComponents.get(modulePath)
    if (!component) {
      component = defineAsyncComponent(async () => {
        const module = await loadModule(modulePath)
        return module?.default ?? EmptyComponent
      })
      asyncComponents.set(modulePath, component)
    }
    return component
  }

  const initializeSubscriptionStore = async () => {
    if (hasEnterpriseModule) {
      try {
        const module = await loadModule(moduleImports.subscriptionStore)
        if (module?.subscriptionStore) {
          subscriptionStore.value = module.subscriptionStore
        }
      } catch (error) {
        console.warn('Enterprise subscription store not available:', error)
      }
    }
  }

  return {
    hasEnterpriseModule,
    subscriptionStore: readonly(subscriptionStore),
    initializeSubscriptionStore,
    loadModule,
    moduleImports,
    enterpriseComponent,
    NotAvailableComponent,
  }
}
