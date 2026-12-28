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
import { computed, toRef } from 'vue'
import { toast } from 'vue-sonner'
import type { Agent } from '@/types/agent'
import { AI_BUILDERS, buildAiInstallPrompt, buildWidgetCsp, buildWidgetEmbed, widgetFrameSources } from '@/utils/widgetEmbed'
import AiInstallPromptButton from '@/components/agent/AiInstallPromptButton.vue'
import AiInstallPromptPreview from '@/components/agent/AiInstallPromptPreview.vue'
import { useWidgetFrameHost } from '@/composables/useWidgetFrameHost'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import WidgetAllowedDomains from './WidgetAllowedDomains.vue'

interface Widget {
  id: string;
  [key: string]: any;
}

const props = defineProps({
  widget: {
    type: Object as () => Widget | null,
    required: true
  },
  widgetUrl: {
    type: String,
    required: true
  },
  widgetLoading: {
    type: Boolean,
    required: true
  },
  agent: {
    type: Object as () => Agent,
    required: true
  }
})

const emit = defineEmits(['copy-widget-code', 'copy-iframe-code', 'copy-backend-code'])

// Check if token authentication is required
const requiresTokenAuth = computed(() => {
  return props.agent?.require_token_auth ?? false
})

// The exact snippet the Copy button produces (see buildWidgetEmbed) — rendered
// in the preview so what you see always matches what you copy.
const embedCode = computed(() => buildWidgetEmbed(props.widget?.id ?? '', requiresTokenAuth.value))
// For an AI website builder to add it (hosted edition only). Offered with the
// plain snippet only: a token-auth install needs backend work no site builder
// can do from a prompt.
const { hasEnterpriseModule, enterpriseComponent, moduleImports } = useEnterpriseFeatures()
// "Live on <site>" once their site loads the widget (enterprise; nothing in open source)
const WidgetInstallStatus = enterpriseComponent(moduleImports.widgetInstallStatus)
const aiInstallPrompt = computed(() =>
  props.widget?.id && !requiresTokenAuth.value ? buildAiInstallPrompt(embedCode.value) : '',
)

// For sites that set a Content-Security-Policy: these give the chat its own frame
const { frameHost, loaded: frameHostLoaded } = useWidgetFrameHost(toRef(() => props.widget?.id))
const frameSources = computed(() => widgetFrameSources(frameHost.value))
const scriptCsp = computed(() => buildWidgetCsp(frameSources.value))
const iframeCsp = computed(() => buildWidgetCsp(frameSources.value, false))

const copyWidgetCode = () => {
  emit('copy-widget-code')
}

const copyIframeCode = () => {
  emit('copy-iframe-code')
}

const copyBackendCode = () => {
  emit('copy-backend-code')
}

// Check if this is an "Ask Anything" style agent
const isAskAnythingStyle = computed(() => {
  return props.agent?.customization?.chat_style === 'ASK_ANYTHING'
})

// Per-page overrides + JS control examples. Placement defaults live in the
// Customization tab; these snippets are for developers who need more.
const configExampleCode = `<script>
  window.chattermateConfig = {
    displayMode: 'sidebar-right', // 'floating' | 'sidebar-left' | 'sidebar-right' | 'search-bar'
    position: { side: 'right', bottom: 20, offset: 20 },
    width: 400,                   // floating window size
    height: 560,
    launcher: false,              // hide the built-in launcher
    trigger: '#my-chat-button',   // your own element opens the chat
    zIndex: 999999
  };
<\/script>`

const jsApiExampleCode = `// From your own code:
ChatterMate.open();                  // open({ message: 'Hi!' }) prefills the input
ChatterMate.close();
ChatterMate.toggle();
ChatterMate.on('unread', (count) => { /* badge your own button */ });
ChatterMate.on('ready', () => { /* widget loaded */ });

// Single-page apps — switch identity without reloading the page:
ChatterMate.identify(token);         // after login (token from your backend)
ChatterMate.logout();                // after logout: back to anonymous
ChatterMate.destroy();               // remove the widget from the page
ChatterMate.reload();                // rebuild it (also brings back a destroyed widget)

// Or with no JavaScript at all:
<button data-chattermate-open>Chat with us</button>`

const copyText = (text: string) => {
  if (!navigator.clipboard) {
    toast.error('Clipboard unavailable — copy the snippet manually')
    return
  }
  navigator.clipboard.writeText(text)
    .then(() => toast.success('Copied to clipboard'))
    .catch(() => toast.error('Copy failed — copy the snippet manually'))
}

// The framed widget page: runs on our origin and honours the allowed domains
const iframeUrl = computed(() => {
  if (!props.widget?.id) return ''
  return `${props.widgetUrl}/api/v1/widgets/${props.widget.id}/frame`
})

// Generate iframe embed code
const iframeEmbedCode = computed(() => {
  if (!props.widget?.id) return ''
  return `<iframe src="${iframeUrl.value}" width="100%" height="600" frameborder="0" title="AI Assistant" allow="clipboard-write *"></iframe>`
})
</script>

<template>
  <div class="widget-tab">
    <section class="detail-section">
      <h3 class="section-title">Go live on your website</h3>
      <p class="section-description">
        Paste the code below into your site, just before <code>&lt;/body&gt;</code>, on every page. Your chat appears there straight away.
      </p>
      <WidgetInstallStatus v-if="hasEnterpriseModule && widget" :widget-id="widget.id" class="install-status" />

      <div class="widget-info">
        <h4 class="widget-section-title">Embed Code</h4>
        <div v-if="widgetLoading" class="loading-indicator">
          <div class="loading-spinner"></div>
          Loading widget info...
        </div>
        <div v-else-if="widget" class="widget-code-section">
          <!-- Token-based authentication (when require_token_auth is enabled) -->
          <template v-if="requiresTokenAuth">
            <div class="auth-badge">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M12 15V17M6 21H18C19.1046 21 20 20.1046 20 19V13C20 11.8954 19.1046 11 18 11H6C4.89543 11 4 11.8954 4 13V19C4 20.1046 4.89543 21 6 21ZM16 11V7C16 4.79086 14.2091 3 12 3C9.79086 3 8 4.79086 8 7V11H16Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              </svg>
              Token Authentication Required
            </div>

            <p class="code-description">
              This agent requires token authentication. Your backend must generate a token using the ChatterMate API before loading the widget.
            </p>

            <!-- Step 1: Get API Key -->
            <div class="setup-step">
              <div class="step-header">
                <span class="step-number">1</span>
                <h5 class="step-title">Get your API Key</h5>
              </div>
              <p class="step-description">
                Go to <strong>Settings &gt; Widget Apps</strong> to create a Widget App and get your API key.
                Keep this key secure - it should only be used server-side.
              </p>
            </div>

            <!-- Step 2: Backend Token Generation -->
            <div class="setup-step">
              <div class="step-header">
                <span class="step-number">2</span>
                <h5 class="step-title">Generate token (Server-side)</h5>
              </div>
              <p class="step-description">
                Create a backend endpoint that calls the ChatterMate API to generate a token:
              </p>
              <div class="code-block">
                <pre><code>// Your backend endpoint (e.g., /api/chat-token)
const response = await fetch('{{ widgetUrl }}/api/v1/generate-token', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'Authorization': 'Bearer YOUR_API_KEY'  // From Widget Apps
  },
  body: JSON.stringify({
    widget_id: '{{ widget.id }}',
    external_id: '12345',  // Your own ID for this user
    customer_email: 'user@example.com',  // Optional
    ttl_seconds: 3600  // Token validity (1 hour)
  })
});

const { data } = await response.json();
// Return data.token to your frontend</code></pre>
                <button class="copy-button" @click="copyBackendCode" title="Copy backend code">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                    <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </button>
              </div>
            </div>

            <!-- Step 3: Frontend Integration -->
            <div class="setup-step">
              <div class="step-header">
                <span class="step-number">3</span>
                <h5 class="step-title">Add to your website (Client-side)</h5>
              </div>
              <p class="step-description">
                Add this code to your HTML, replacing <code>/api/chattermate</code> with your backend endpoint:
              </p>
              <div class="code-block">
                <pre><code>{{ embedCode }}</code></pre>
                <button class="copy-button" @click="copyWidgetCode" title="Copy to clipboard">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                    <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </button>
              </div>
            </div>

            <div class="info-box warning">
              <div class="info-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M12 9V13M12 17H12.01M5.07183 19H18.9282C20.4678 19 21.4301 17.3333 20.6603 16L13.7321 4C12.9623 2.66667 11.0377 2.66667 10.2679 4L3.33975 16C2.56995 17.3333 3.53223 19 5.07183 19Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
              </div>
              <div class="info-content">
                <p><strong>Security Note:</strong> Never expose your API key in client-side code. The token generation must happen on your server.</p>
              </div>
            </div>
          </template>

          <!-- Simple integration (no token auth required) -->
          <template v-else>
            <p class="code-description">
              Add this code snippet to your website's HTML, just before the closing <code>&lt;/body&gt;</code> tag:
            </p>
            <div class="code-block">
              <pre><code>{{ embedCode }}</code></pre>
              <button class="copy-button" @click="copyWidgetCode" title="Copy to clipboard">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                  <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
            </div>
            <div v-if="hasEnterpriseModule" class="ai-install">
              <AiInstallPromptButton :prompt="aiInstallPrompt" size="compact" />
              <span class="ai-hint">For {{ AI_BUILDERS }}.</span>
            </div>
            <AiInstallPromptPreview v-if="hasEnterpriseModule" :prompt="aiInstallPrompt" class="ai-preview" />
            <div class="info-box">
              <div class="info-icon">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2"/>
                  <path d="M12 16V12M12 8H12.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
                </svg>
              </div>
              <div class="info-content">
                <p>The widget will appear as a chat button in the bottom right corner of your website. No authentication setup required.</p>
              </div>
            </div>
          </template>

          <div v-if="frameHostLoaded && frameSources.length" class="csp-note">
            <p class="code-description">
              If your site sets a <strong>Content-Security-Policy</strong>, add these sources so the chat runs in its own secure frame:
            </p>
            <div class="code-block">
              <pre><code>{{ scriptCsp }}</code></pre>
              <button class="copy-button" @click="copyText(scriptCsp)" title="Copy CSP sources">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                  <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Per-page overrides + JS API -->
      <div v-if="widget" class="widget-info">
        <WidgetAllowedDomains :widget-id="widget.id" />
      </div>

      <div class="widget-info">
        <h4 class="widget-section-title">Customize &amp; control (optional)</h4>
        <div class="widget-code-section">
          <p class="code-description">
            Placement, size and launcher visibility are set in the <strong>Customization</strong> tab.
            To override them on a specific page, set <code>window.chattermateConfig</code> before the loader script:
          </p>
          <div class="code-block">
            <pre><code>{{ configExampleCode }}</code></pre>
            <button class="copy-button" @click="copyText(configExampleCode)" title="Copy to clipboard">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </div>
          <p class="code-description">
            Open, close and react to the widget from your own button:
          </p>
          <div class="code-block">
            <pre><code>{{ jsApiExampleCode }}</code></pre>
            <button class="copy-button" @click="copyText(jsApiExampleCode)" title="Copy to clipboard">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </div>
        </div>
      </div>

      <!-- Iframe Integration Section for Ask Anything Style -->
      <div v-if="isAskAnythingStyle && !requiresTokenAuth" class="widget-info">
        <h4 class="widget-section-title">Iframe Integration</h4>
        <div v-if="widgetLoading" class="loading-indicator">
          <div class="loading-spinner"></div>
          Loading iframe info...
        </div>
        <div v-else-if="widget" class="widget-code-section">
          <p class="code-description">
            For "Ask Anything" style agents, you can embed the chat interface directly into your page:
          </p>

          <!-- Iframe Preview -->
          <div class="iframe-preview-section">
            <h5 class="preview-title">Preview</h5>
            <div class="iframe-preview-container">
              <iframe
                :src="iframeUrl"
                class="iframe-preview"
                frameborder="0"
                title="AI Assistant Preview"
                allow="clipboard-write *"
              ></iframe>
            </div>
          </div>

          <!-- Iframe Code -->
          <div class="code-block">
            <pre><code>{{ iframeEmbedCode }}</code></pre>
            <button class="copy-button" @click="copyIframeCode" title="Copy iframe code">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </div>

          <div v-if="frameHostLoaded && frameSources.length" class="csp-note">
            <p class="code-description">
              If your site sets a <strong>Content-Security-Policy</strong>, add these sources so the chat runs in its own secure frame:
            </p>
            <div class="code-block">
              <pre><code>{{ iframeCsp }}</code></pre>
              <button class="copy-button" @click="copyText(iframeCsp)" title="Copy CSP sources">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M8 4V16C8 17.1046 8.89543 18 10 18H18C19.1046 18 20 17.1046 20 16V7.41421C20 6.88378 19.7893 6.37507 19.4142 6L16 2.58579C15.6249 2.21071 15.1162 2 14.5858 2H10C8.89543 2 8 2.89543 8 4Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                  <path d="M16 18V20C16 21.1046 15.1046 22 14 22H6C4.89543 22 4 21.1046 4 20V8C4 6.89543 4.89543 6 6 6H8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
            </div>
          </div>

          <div class="info-box">
            <div class="info-icon">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              </svg>
            </div>
            <div class="info-content">
              <p><strong>Tip:</strong> Perfect for embedding directly into help pages, contact forms, or dedicated support sections.</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.csp-note {
  margin-top: var(--space-md);
}

.widget-tab {
  max-width: 900px;
  margin: 0 auto;
  width: 100%;
  padding: 0 var(--space-lg);
}

.detail-section {
  margin-bottom: var(--space-xl);
}

.section-title {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 600;
  color: var(--text);
  margin: 0 0 6px;
}

.section-description {
  color: var(--muted);
  font-size: 14px;
  margin-bottom: 22px;
  line-height: 1.6;
}

.install-status {
  margin: -12px 0 22px;
}

.widget-section-title {
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
  margin-bottom: var(--space-md);
}

.widget-info {
  background: var(--surface);
  border-radius: var(--radius-lg);
  padding: var(--space-xl);
  width: 100%;
  border: 1px solid var(--o08);
  margin-bottom: var(--space-xl);
}

.widget-code-section {
  display: flex;
  flex-direction: column;
  gap: var(--space-lg);
}

/* Auth badge for token authentication */
.auth-badge {
  display: inline-flex;
  align-items: center;
  gap: var(--space-sm);
  background: var(--accent-bg-12);
  color: var(--accent-ink);
  padding: var(--space-sm) var(--space-md);
  border-radius: var(--radius-chip);
  font-size: var(--text-sm);
  font-weight: 500;
  width: fit-content;
  margin-bottom: var(--space-md);
}

.code-description {
  color: var(--muted);
  font-size: 14px;
  line-height: 1.6;
  margin: 0;
}

.code-description code {
  background: var(--o06);
  padding: 2px 6px;
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 0.9em;
  color: var(--accent-ink);
}

/* Setup steps */
.setup-step {
  background: var(--bg-deep);
  border-radius: var(--radius-md);
  padding: var(--space-lg);
  border: 1px solid var(--o08);
}

.step-header {
  display: flex;
  align-items: center;
  gap: var(--space-md);
  margin-bottom: var(--space-sm);
}

.step-number {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border-radius: 50%;
  font-size: var(--text-sm);
  font-weight: 600;
  flex-shrink: 0;
}

.step-title {
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
  margin: 0;
}

.step-description {
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
  margin: 0 0 var(--space-md) 0;
  padding-left: calc(28px + var(--space-md));
}

.step-description strong {
  color: var(--text);
}

/* Code block styling */
.code-block {
  position: relative;
  background: var(--bg-deep);
  border: 1px solid var(--o10);
  border-radius: 14px;
  overflow: hidden;
}

.code-block pre {
  margin: 0;
  padding: 20px;
  overflow-x: auto;
}

.code-block code {
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.7;
  color: var(--code);
  white-space: pre;
  display: block;
}

.code-block .copy-button {
  position: absolute;
  top: var(--space-sm);
  right: var(--space-sm);
  background: var(--o06);
  border: 1px solid var(--o14);
  border-radius: var(--radius-chip);
  color: var(--muted);
}

.code-block .copy-button:hover {
  background: var(--o14);
  color: var(--text);
}

.copy-button {
  background: var(--o06);
  border: 1px solid var(--o14);
  padding: var(--space-sm);
  border-radius: var(--radius-chip);
  cursor: pointer;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: all 0.2s ease;
}

.copy-button:hover {
  background: var(--o14);
  color: var(--text);
}

.loading-indicator {
  font-size: var(--text-sm);
  color: var(--muted);
  padding: var(--space-xl);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-sm);
  background: var(--bg-deep);
  border-radius: var(--radius-md);
}

.loading-spinner {
  width: 20px;
  height: 20px;
  border: 2px solid var(--o10);
  border-radius: 50%;
  border-top-color: var(--accent-ink);
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* Info box */
.info-box {
  display: flex;
  background: var(--bg-deep);
  padding: var(--space-md) var(--space-lg);
  border-radius: var(--radius-md);
  border-left: 3px solid var(--accent-ink);
  gap: var(--space-md);
  align-items: flex-start;
}

.info-box.warning {
  border-left-color: var(--c-teal);
  background: var(--teal-bg);
}

.info-box .info-icon {
  flex-shrink: 0;
  color: var(--accent-ink);
}

.info-box.warning .info-icon {
  color: var(--c-teal);
}

.info-content p {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--muted);
  line-height: 1.6;
}

.info-content strong {
  color: var(--text);
}

/* Iframe integration styles */
.iframe-preview-section {
  margin-bottom: var(--space-lg);
}

.preview-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--muted);
  margin-bottom: var(--space-md);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.iframe-preview-container {
  background: var(--bg-deep);
  border-radius: var(--radius-lg);
  padding: var(--space-md);
  border: 1px solid var(--o08);
}

.iframe-preview {
  width: 100%;
  height: 450px;
  border-radius: var(--radius-md);
  background: var(--bg2);
  display: block;
}

@media (max-width: 768px) {
  .widget-tab {
    padding: 0 var(--space-md);
  }

  .widget-info {
    padding: var(--space-lg);
  }

  .step-description {
    padding-left: 0;
    margin-top: var(--space-sm);
  }

  .code-block pre {
    padding: var(--space-md);
  }

  .code-block code {
    font-size: 12px;
  }

  .iframe-preview {
    height: 350px;
  }
}

.ai-install {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}

.ai-hint {
  font-size: 12.5px;
  color: var(--muted2);
}

.ai-preview {
  margin-top: 12px;
}
</style> 