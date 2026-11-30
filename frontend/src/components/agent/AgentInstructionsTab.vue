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
import { computed, onMounted, ref, watch } from 'vue'
import { agentService } from '@/services/agent'
import { useAgentEdit } from '@/composables/useAgentEdit'
import { useSubscriptionStorage } from '@/utils/storage'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import { useFeatureLock } from '@/composables/useFeatureLock'
import UpgradeModal from '@/components/common/UpgradeModal.vue'
import LockedNote from '@/components/common/LockedNote.vue'

interface UserGroup {
  id: string;
  name: string;
}

const props = defineProps({
  instructions: {
    type: String,
    required: true
  },
  guardrailPrompt: {
    type: String as () => string | null,
    default: null
  },
  guardrailEnabled: {
    type: Boolean,
    default: true
  },
  transferToHuman: {
    type: Boolean,
    required: true
  },
  aiRepliesEnabled: {
    type: Boolean,
    default: true
  },
  offlineMessage: {
    type: String as () => string | null,
    default: null
  },
  offlineAskEmail: {
    type: Boolean,
    default: true
  },
  handoverNoticeEnabled: {
    type: Boolean,
    default: true
  },
  handoverMessage: {
    type: String as () => string | null,
    default: null
  },
  channelQuickReplies: {
    type: Boolean,
    default: false
  },
  askForRating: {
    type: Boolean,
    required: true
  },
  handoffCollectEmail: {
    type: Boolean,
    default: true
  },
  handoffCollectName: {
    type: Boolean,
    default: true
  },
  userGroups: {
    type: Array as () => UserGroup[],
    required: true
  },
  selectedGroupIds: {
    type: Array as () => string[],
    required: true
  },
  loadingGroups: {
    type: Boolean,
    required: true
  },
  isEditing: {
    type: Boolean,
    required: true
  },
  agent: {
    type: Object as () => any,
    required: true
  }
})

const emit = defineEmits([
  'save-agent'
])

// Initialize agent edit composable
const { generateInstructions, isLoading, error } = useAgentEdit(props.agent)

// Subscription and rating feature checking
const subscriptionStorage = useSubscriptionStorage()
const { hasEnterpriseModule } = useEnterpriseFeatures()
const isSubscriptionActive = computed(() => subscriptionStorage.isSubscriptionActive())

// Check if rating feature is available
const hasRatingFeature = computed(() => {
  return subscriptionStorage.hasFeature('rating')
})

// Check if rating is locked
const isRatingLocked = computed(() => {
  // Only lock if enterprise module exists
  if (!hasEnterpriseModule) {
    return false
  }
  return !hasRatingFeature.value || !isSubscriptionActive.value
})

// Your own offline text is a paid feature; Free sends the default
const { isLocked } = useFeatureLock()
const isOfflineMessageLocked = computed(() => isLocked('offline-message'))
// The same for the teammate-joined text; switching it off is on every plan
const isHandoverMessageLocked = computed(() => isLocked('handover-message'))

// Upgrade modal state
const showUpgradeModal = ref(false)

// Modal functions
const closeUpgradeModal = () => {
  showUpgradeModal.value = false
}

const handleUpgrade = () => {
  window.location.href = '/settings/subscription'
}

// Create local state for all editable fields
const localInstructions = ref(props.instructions)
// The box shows the real shipped rule so it can be read and edited, rather than a
// prose summary of it — that summary drifted from the actual wording the first
// time the default changed. NULL in the database still means "follow the shipped
// default", so an agent left untouched keeps picking up improvements: on save we
// send null whenever the text is empty or still identical to the default.
const localGuardrailPrompt = ref(props.guardrailPrompt ?? '')
const defaultGuardrailPrompt = ref('')
const localGuardrailEnabled = ref(props.guardrailEnabled)

const isGuardrailDefault = computed(() => {
  const text = localGuardrailPrompt.value.trim()
  return !text || text === defaultGuardrailPrompt.value.trim()
})
const localTransferToHuman = ref(props.transferToHuman)
const localAiRepliesEnabled = ref(props.aiRepliesEnabled)
// Empty means the default text, which the box shows as its placeholder.
// Fetched rather than copied here, so it can't drift from what is sent.
const localOfflineMessage = ref(props.offlineMessage ?? '')
const defaultOfflineMessage = ref('')
const localOfflineAskEmail = ref(props.offlineAskEmail)
// The same default-as-placeholder rule as the offline message
const localHandoverNoticeEnabled = ref(props.handoverNoticeEnabled)
const localHandoverMessage = ref(props.handoverMessage ?? '')
const defaultHandoverMessage = ref('')
const localChannelQuickReplies = ref(props.channelQuickReplies)
const localAskForRating = ref(props.askForRating)
const localHandoffCollectEmail = ref(props.handoffCollectEmail)
const localHandoffCollectName = ref(props.handoffCollectName)
const localSelectedGroupIds = ref<string[]>([...props.selectedGroupIds])

// Watch for changes in props to update local state
// Show the shipped rule when this agent has not written its own. Fetched rather
// than duplicated here so the box can never drift from the wording actually sent
// to the model. If it fails, the box stays empty and still means "use the
// default" — the feature degrades to what it was before.
onMounted(async () => {
  try {
    defaultGuardrailPrompt.value = await agentService.getGuardrailDefault()
    if (!localGuardrailPrompt.value.trim()) {
      localGuardrailPrompt.value = defaultGuardrailPrompt.value
    }
  } catch (e) {
    console.error('Could not load the default guardrail rule:', e)
  }
})

onMounted(async () => {
  try {
    defaultOfflineMessage.value = await agentService.getOfflineMessageDefault()
  } catch (e) {
    console.error('Could not load the default offline message:', e)
  }
})

onMounted(async () => {
  try {
    defaultHandoverMessage.value = await agentService.getHandoverMessageDefault()
  } catch (e) {
    console.error('Could not load the default teammate joined message:', e)
  }
})

watch(() => props.offlineMessage, (v) => { localOfflineMessage.value = v ?? '' })
watch(() => props.offlineAskEmail, (v) => { localOfflineAskEmail.value = v })
watch(() => props.handoverNoticeEnabled, (v) => { localHandoverNoticeEnabled.value = v })
watch(() => props.handoverMessage, (v) => { localHandoverMessage.value = v ?? '' })

watch(() => props.guardrailPrompt, (v) => {
  localGuardrailPrompt.value = v ?? defaultGuardrailPrompt.value
})
watch(() => props.guardrailEnabled, (v) => { localGuardrailEnabled.value = v })

watch(() => props.instructions, (newValue) => {
  localInstructions.value = newValue
})

watch(() => props.transferToHuman, (newValue) => {
  localTransferToHuman.value = newValue
})

watch(() => props.aiRepliesEnabled, (newValue) => {
  localAiRepliesEnabled.value = newValue
})

watch(() => props.channelQuickReplies, (newValue) => {
  localChannelQuickReplies.value = newValue
})

watch(() => props.askForRating, (newValue) => {
  localAskForRating.value = newValue
})

watch(() => props.handoffCollectEmail, (newValue) => {
  localHandoffCollectEmail.value = newValue
})

watch(() => props.handoffCollectName, (newValue) => {
  localHandoffCollectName.value = newValue
})

watch(() => props.selectedGroupIds, (newValue) => {
  localSelectedGroupIds.value = [...newValue]
}, { deep: true })

const transferReasons = [
  "Knowledge gaps",
  "Need human contact",
  "Customer frustration",
  "High priority issues",
  "Compliance matters"
]

const tooltipContent = computed(() => {
  return `Auto-transfer when:\n${transferReasons.map(reason => `• ${reason}`).join('\n')}`
})

const ratingTooltipContent = computed(() => {
  return `Enable to:\n• Request feedback after chat ends\n• Collect star ratings (1-5)\n• Gather optional comments\n• Track customer satisfaction`
})

// AI generation state
const showAIPrompt = ref(false)
const aiPrompt = ref('')

const handleGenerateWithAI = async () => {
  if (!aiPrompt.value.trim()) return
  
  try {
    const generatedInstructions = await generateInstructions(aiPrompt.value)
    if (generatedInstructions.length > 0) {
      // Join the generated instructions with newlines
      localInstructions.value = generatedInstructions.join('\n')
      showAIPrompt.value = false
      aiPrompt.value = ''
    }
  } catch (err) {
    console.error('Failed to generate instructions:', err)
  }
}

// Handle rating toggle with feature check
const handleRatingToggle = (event: Event) => {
  const newValue = (event.target as HTMLInputElement).checked
  
  if (newValue && isRatingLocked.value && hasEnterpriseModule) {
    // Prevent the toggle and show upgrade modal only if enterprise module exists
    event.preventDefault()
    ;(event.target as HTMLInputElement).checked = false
    showUpgradeModal.value = true
    return
  }
  
  localAskForRating.value = newValue
}

const handleSave = () => {
  emit('save-agent', {
    instructions: localInstructions.value,
    // null when untouched, so this agent keeps following the shipped default
    // rather than freezing a copy of today's wording.
    guardrailPrompt: isGuardrailDefault.value ? null : localGuardrailPrompt.value.trim(),
    guardrailEnabled: localGuardrailEnabled.value,
    transferToHuman: localTransferToHuman.value,
    aiRepliesEnabled: localAiRepliesEnabled.value,
    // null goes back to the default, which follows any improvement to it
    offlineMessage: localOfflineMessage.value.trim() || null,
    offlineAskEmail: localOfflineAskEmail.value,
    handoverNoticeEnabled: localHandoverNoticeEnabled.value,
    handoverMessage: localHandoverMessage.value.trim() || null,
    channelQuickReplies: localChannelQuickReplies.value,
    askForRating: localAskForRating.value,
    handoffCollectEmail: localHandoffCollectEmail.value,
    handoffCollectName: localHandoffCollectName.value,
    selectedGroupIds: localSelectedGroupIds.value
  })
}
</script>

<template>
  <div class="instructions-tab">
    <!-- Instructions Section -->
    <section class="detail-section instructions-section">
      <div class="instructions-header">
        <h4 class="section-title">Instructions</h4>
        <button 
          class="ai-generate-button" 
          @click="showAIPrompt = true"
          :disabled="isLoading"
          v-if="isEditing"
        >
          <span class="ai-icon">✨</span>
          Generate with AI
        </button>
      </div>
      
      <!-- AI Prompt Modal -->
      <div v-if="showAIPrompt" class="ai-prompt-modal">
        <div class="ai-prompt-content">
          <h5>Generate Instructions with AI</h5>
          <textarea 
            v-model="aiPrompt"
            placeholder="Describe what you want your agent to do. For example: 'Create a customer support agent that helps with product returns and exchanges'"
            rows="4"
            class="ai-prompt-textarea"
          ></textarea>
          <div v-if="error" class="error-message">{{ error }}</div>
          <div class="ai-prompt-actions">
            <button 
              class="cancel-ai-button" 
              @click="showAIPrompt = false"
              :disabled="isLoading"
            >
              Cancel
            </button>
            <button 
              class="generate-ai-button" 
              @click="handleGenerateWithAI"
              :disabled="isLoading || !aiPrompt.trim()"
            >
              {{ isLoading ? 'Generating...' : 'Generate' }}
            </button>
          </div>
        </div>
      </div>
      
      <textarea 
        class="instructions-textarea" 
        v-model="localInstructions"
        rows="6" 
        placeholder="Enter instructions for the agent..."
        :readonly="!isEditing"
      ></textarea>
    </section>

    <!-- Guardrail Section -->
    <section class="detail-section guardrail-section">
      <div class="toggle-header">
        <h4 class="section-title">Guardrail</h4>
        <label class="switch">
          <input type="checkbox" v-model="localGuardrailEnabled" :disabled="!isEditing">
          <span class="slider"></span>
        </label>
      </div>
      <p class="helper-text">
        Keeps the agent on topics related to your business, so visitors can't use it as a
        general-purpose AI. Protection against prompt injection and against revealing its
        configuration is always on and isn't affected by this switch.
      </p>

      <template v-if="localGuardrailEnabled">
        <textarea
          class="instructions-textarea"
          v-model="localGuardrailPrompt"
          rows="5"
          :readonly="!isEditing"
          placeholder="Leave empty to use the platform default."
        ></textarea>
        <p class="helper-text">
          <template v-if="isGuardrailDefault">
            This is the platform default. Edit it to suit your business — for example if you
            <em>are</em> a tutoring, coding-education or copywriting service, so those requests
            should be answered.
          </template>
          <template v-else>
            Your own rule, replacing the platform default. Clear the box to go back to the default.
          </template>
          Use <code>{org}</code> to refer to your business name.
        </p>
      </template>
    </section>

    <!-- What customers get while the agent is Offline -->
    <section class="detail-section offline-message-section">
      <h4 class="section-title">
        Offline Message
        <font-awesome-icon v-if="isOfflineMessageLocked" icon="fa-solid fa-lock" class="lock-icon" />
      </h4>
      <p class="helper-text">
        Sent once per conversation while this agent is Offline, on your website and every channel.
      </p>
      <!-- On a plan without it: the text customers get, and how to change it -->
      <template v-if="isOfflineMessageLocked">
        <p class="default-notice-text">{{ defaultOfflineMessage }}</p>
        <LockedNote feature="offline_message" action="to write your own offline message." />
      </template>
      <template v-else>
        <textarea
          class="instructions-textarea"
          v-model="localOfflineMessage"
          rows="2"
          maxlength="500"
          aria-label="Offline message"
          :placeholder="defaultOfflineMessage"
          :readonly="!isEditing"
        ></textarea>
        <p class="helper-text">Leave empty to send the default shown.</p>
      </template>
      <div class="toggle-header offline-ask-email">
        <span class="subsection-title">Ask for their email</span>
        <label class="switch">
          <input type="checkbox" v-model="localOfflineAskEmail" :disabled="!isEditing" aria-label="Ask for their email">
          <span class="slider"></span>
        </label>
      </div>
      <p class="helper-text">On your website, ask visitors we have no email for, so your reply reaches them.</p>
    </section>

    <!-- Transfer and Rating Section -->
    <section class="detail-section">
      <div class="transfer-section">
        <!-- Whether the AI answers at all. Off makes every other automated
             setting below moot, so they are hidden rather than left to
             contradict it. -->
        <div class="transfer-toggle">
          <div class="toggle-header">
            <h4 class="section-title">Let AI Answer</h4>
            <label class="switch">
              <input type="checkbox"
                v-model="localAiRepliesEnabled"
                :disabled="!isEditing"
              >
              <span class="slider"></span>
            </label>
          </div>
          <p class="helper-text">
            Turn this off to send every chat straight to your team. The AI won't reply.
          </p>
        </div>

        <!-- The AI's choices as tappable buttons where the channel can show them -->
        <div v-if="localAiRepliesEnabled" class="transfer-toggle">
          <div class="toggle-header">
            <h4 class="section-title">Reply Buttons</h4>
            <label class="switch">
              <input type="checkbox"
                v-model="localChannelQuickReplies"
                :disabled="!isEditing"
                aria-label="Reply buttons"
              >
              <span class="slider"></span>
            </label>
          </div>
          <p class="helper-text">
            Offer choices as tappable buttons in the website chat, WhatsApp, Messenger, Instagram and Telegram.
          </p>
        </div>

        <!-- Transfer toggle -->
        <div v-if="localAiRepliesEnabled" class="transfer-toggle">
          <div class="toggle-header">
            <h4 class="section-title">Transfer to Human</h4>
            <label class="switch" v-tooltip="tooltipContent">
              <input type="checkbox"
                v-model="localTransferToHuman"
                :disabled="!isEditing"
              >
              <span class="slider"></span>
            </label>
          </div>
          <p class="helper-text">Enable automatic transfer to human agents when needed</p>
        </div>

        <!-- What applies while Transfer to Human is on, grouped under it.
             Also shown for a human-only agent: its Transfer Groups are the
             queue its chats land in, so that one setting still matters. -->
        <div
          v-if="localTransferToHuman || !localAiRepliesEnabled"
          class="transfer-options"
          :class="{ 'transfer-options--nested': localAiRepliesEnabled }"
        >
          <template v-if="localAiRepliesEnabled && localTransferToHuman">
            <!-- Collect contact details at handoff -->
            <div class="transfer-option handoff-collect">
              <div class="option-row">
                <span class="option-label">Ask for email at handoff</span>
                <label class="switch">
                  <input type="checkbox" v-model="localHandoffCollectEmail" :disabled="!isEditing">
                  <span class="slider"></span>
                </label>
              </div>
              <div class="option-row">
                <span class="option-label">Ask for name at handoff (optional)</span>
                <label class="switch">
                  <input type="checkbox" v-model="localHandoffCollectName" :disabled="!isEditing">
                  <span class="slider"></span>
                </label>
              </div>
              <p class="option-hint">Collect contact details when a chat is handed to a human, so your team can follow up.</p>
            </div>

            <!-- What a channel customer gets when someone on the team takes over -->
            <div class="transfer-option handover-message-section">
              <div class="option-row">
                <span class="option-label">Teammate joined message</span>
                <label class="switch">
                  <input type="checkbox" v-model="localHandoverNoticeEnabled" :disabled="!isEditing" aria-label="Teammate joined message">
                  <span class="slider"></span>
                </label>
              </div>
              <p class="option-hint">
                Sent on messaging channels when someone on your team takes over a chat. Your website chat shows this on its own.
                Turn it off if your team introduces themselves.
              </p>
              <template v-if="localHandoverNoticeEnabled">
                <template v-if="isHandoverMessageLocked">
                  <!-- The text customers get, shaped like the box Starter+ edits;
                       the lock is on the wording only, the switch works on every plan -->
                  <div class="notice-preview" aria-readonly="true">
                    <span class="default-notice-text">{{ defaultHandoverMessage }}</span>
                    <font-awesome-icon icon="fa-solid fa-lock" class="lock-icon" />
                  </div>
                  <LockedNote class="option-upgrade" feature="handover_message" action="to write your own message." />
                </template>
                <template v-else>
                  <textarea
                    class="instructions-textarea notice-textarea"
                    v-model="localHandoverMessage"
                    rows="2"
                    maxlength="500"
                    aria-label="Teammate joined message text"
                    :placeholder="defaultHandoverMessage"
                    :readonly="!isEditing"
                  ></textarea>
                  <p class="option-hint option-hint--after">Leave empty to send the default shown.</p>
                </template>
              </template>
            </div>
          </template>

          <!-- Group selection -->
          <div class="transfer-option transfer-groups">
            <span class="option-label">Transfer Groups</span>
            <p v-if="userGroups.length" class="option-hint">Select groups that can handle transferred chats</p>

            <div v-if="!loadingGroups">
              <div v-if="userGroups.length" class="groups-list">
                <label v-for="group in userGroups" :key="group.id" class="group-item">
                  <input
                    type="checkbox"
                    :value="group.id"
                    v-model="localSelectedGroupIds"
                    :disabled="!isEditing"
                  >
                  <span>{{ group.name }}</span>
                </label>
              </div>
              <div v-else class="no-groups-message">
                <p>No groups available.</p>
                <router-link to="/human-agents" class="create-group-link">
                  Create Group <font-awesome-icon icon="fa-solid fa-arrow-right" />
                </router-link>
              </div>
            </div>

            <div v-else class="loading-groups">
              Loading groups...
            </div>
          </div>
        </div>

        <!-- Ask for Rating -->
        <div class="rating-toggle">
          <div class="toggle-header">
            <h4 class="section-title">
              Ask for Rating
              <font-awesome-icon v-if="hasEnterpriseModule && isRatingLocked" icon="fa-solid fa-lock" class="lock-icon" />
            </h4>
            <label class="switch" :class="{ 'locked': isRatingLocked }" v-tooltip="ratingTooltipContent">
              <input type="checkbox" 
                :checked="localAskForRating"
                @change="handleRatingToggle"
                :disabled="!isEditing || (isRatingLocked && !localAskForRating)"
              >
              <span class="slider" :class="{ 'locked': isRatingLocked }"></span>
            </label>
          </div>
          <LockedNote v-if="hasEnterpriseModule && isRatingLocked" feature="rating" action="to ask customers for a rating." />
          <p v-else class="helper-text">Request customer feedback when chats end</p>
          <p class="helper-text channel-note">
            <font-awesome-icon icon="fa-solid fa-circle-info" class="info-icon" />
            Ratings are collected on the built-in chat widget only — not on connected messaging channels (Telegram, WhatsApp, Messenger, Instagram, Slack, Email, SMS, LINE).
          </p>
        </div>
      </div>
    </section>

    <!-- Save Button -->
    <div v-if="isEditing" class="save-section">
      <button class="save-button" @click="handleSave">
        Save Changes
      </button>
    </div>

    <UpgradeModal
      v-if="hasEnterpriseModule && showUpgradeModal"
      title="Unlock customer ratings"
      description="Ask customers to rate the chat when it ends."
      :bullets="['5-star ratings', 'Optional comments', 'Satisfaction analytics']"
      feature="rating"
      @close="closeUpgradeModal"
      @upgrade="handleUpgrade"
    />
  </div>
</template>

<style scoped>
.instructions-tab {
  max-width: 1200px;
  margin: 0 auto;
  width: 100%;
  padding: 0 var(--space-lg);
}

.detail-section {
  margin-bottom: var(--space-xl);
  background: var(--surface);
  border: 1px solid var(--o08);
  border-radius: 18px;
  padding: var(--space-lg);
  width: 100%;
}

.instructions-section {
  margin-bottom: var(--space-xl);
}

.instructions-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: var(--space-md);
}

.section-title {
  margin-bottom: 0;
  color: var(--text-color);
  font-size: 1.1rem;
  font-weight: 600;
}

.ai-generate-button {
  display: flex;
  align-items: center;
  gap: var(--space-xs);
  padding: var(--space-sm) var(--space-md);
  background: var(--grad-generate);
  color: var(--on-dark);
  border: none;
  border-radius: var(--radius-md);
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
  transition: all var(--transition-fast);
}

.ai-generate-button:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px color-mix(in srgb, var(--c-purple) 35%, transparent);
}

.ai-generate-button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.ai-icon {
  font-size: 1rem;
}

.ai-prompt-modal {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: color-mix(in srgb, var(--text) 50%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.ai-prompt-content {
  background: var(--surface);
  border: 1px solid var(--o10);
  padding: var(--space-xl);
  border-radius: 20px;
  width: 90%;
  max-width: 500px;
  box-shadow: var(--shadow-lg);
}

.ai-prompt-content h5 {
  margin-bottom: var(--space-md);
  color: var(--text-color);
  font-size: 1.1rem;
  font-weight: 600;
}

.ai-prompt-textarea {
  width: 100%;
  min-height: 100px;
  padding: var(--space-md);
  background: var(--background-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  font-family: inherit;
  font-size: 1rem;
  color: var(--text-color);
  resize: vertical;
  margin-bottom: var(--space-md);
  box-sizing: border-box;
}

.ai-prompt-textarea:focus {
  outline: none;
  border-color: var(--primary-color);
  box-shadow: 0 0 0 2px var(--primary-soft);
}

.error-message {
  color: var(--error-color);
  font-size: var(--text-sm);
  margin-bottom: var(--space-md);
  padding: var(--space-sm);
  background: var(--error-light);
  border-radius: var(--radius-sm);
}

.ai-prompt-actions {
  display: flex;
  gap: var(--space-sm);
  justify-content: flex-end;
}

.cancel-ai-button {
  padding: var(--space-sm) var(--space-md);
  background: var(--background-color);
  color: var(--text-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  cursor: pointer;
  font-weight: 500;
  transition: all 0.2s ease;
}

.cancel-ai-button:hover:not(:disabled) {
  background: var(--background-soft);
}

.generate-ai-button {
  padding: 10px 16px;
  background: var(--grad-generate);
  color: var(--on-dark);
  border: none;
  border-radius: var(--radius-chip);
  cursor: pointer;
  font-size: 13.5px;
  font-weight: var(--font-weight-semibold);
  transition: filter 0.2s ease, transform 0.2s ease;
}

.generate-ai-button:hover:not(:disabled) {
  filter: brightness(1.06);
}

.generate-ai-button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.subsection-title {
  margin-bottom: var(--space-md);
  color: var(--text-muted);
  font-size: 1rem;
  font-weight: 500;
}

.instructions-textarea {
  width: 100%;
  min-height: 150px;
  padding: var(--space-md);
  background: var(--background-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  font-family: inherit;
  font-size: 1rem;
  line-height: 1.6;
  resize: vertical;
  color: var(--text-color);
  transition: border-color 0.2s, box-shadow 0.2s;
  box-sizing: border-box;
}

.instructions-textarea:read-only {
  background: var(--background-alt);
  cursor: default;
}

.instructions-textarea:focus {
  outline: none;
  border-color: var(--primary-color);
  box-shadow: 0 0 0 2px var(--primary-soft);
}

.transfer-section {
  padding-top: var(--space-md);
}

.transfer-toggle {
  margin-bottom: var(--space-xl);
}

.toggle-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: var(--space-sm);
}

.offline-ask-email {
  margin-top: var(--space-md);
}

.default-notice-text {
  margin: 0;
  color: var(--text-color);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.helper-text {
  color: var(--text-muted);
  font-size: var(--text-sm);
  margin-bottom: var(--space-md);
  line-height: 1.5;
}

.channel-note {
  display: flex;
  align-items: flex-start;
  gap: var(--space-xs);
  font-size: var(--text-xs);
  margin-top: calc(-1 * var(--space-xs));
  opacity: 0.85;
}

.channel-note .info-icon {
  margin-top: 2px;
  flex-shrink: 0;
}

.switch {
  position: relative;
  display: inline-block;
  width: 48px;
  height: 24px;
}

.switch input {
  opacity: 0;
  width: 0;
  height: 0;
}

.slider {
  position: absolute;
  cursor: pointer;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: var(--toggle-track-off);
  transition: .4s;
  border-radius: 24px;
}

.slider:before {
  position: absolute;
  content: "";
  height: 18px;
  width: 18px;
  left: 3px;
  bottom: 3px;
  background-color: var(--toggle-knob);
  transition: .4s;
  border-radius: 50%;
  box-shadow: 0 1px 3px color-mix(in srgb, var(--text) 10%, transparent);
}

input:checked + .slider {
  background-color: var(--toggle-on-accent);
}

input:focus + .slider {
  box-shadow: 0 0 1px var(--primary-color);
}

input:checked + .slider:before {
  transform: translateX(24px);
}

/* The settings that apply while Transfer to Human is on, one panel under it */
.transfer-options {
  display: flex;
  flex-direction: column;
  margin-bottom: var(--space-lg);
}

.transfer-options--nested {
  margin-top: calc(-1 * var(--space-md));
  margin-left: var(--space-xs);
  padding-left: var(--space-lg);
  border-left: 2px solid var(--border-color);
}

.transfer-option {
  padding: var(--space-md) 0;
}

.transfer-option + .transfer-option {
  border-top: 1px solid var(--border-color);
}

.transfer-option:first-child {
  padding-top: 0;
}

.option-row + .option-row {
  margin-top: var(--space-xs);
}

.option-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-md);
  min-height: 32px;
}

.option-label {
  display: block;
  color: var(--text-color);
  font-size: var(--text-sm);
  font-weight: 500;
  line-height: 1.4;
}

.option-row .switch {
  flex-shrink: 0;
}

.option-hint {
  margin: var(--space-xs) 0 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.option-hint--after {
  margin-top: var(--space-xs);
}

.notice-preview {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-sm);
  margin-top: var(--space-sm);
  padding: var(--space-sm) var(--space-md);
  background: var(--background-alt);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
}

.notice-preview .lock-icon {
  margin-top: 3px;
  flex-shrink: 0;
}

.notice-textarea {
  min-height: 0;
  margin-top: var(--space-sm);
  padding: var(--space-sm) var(--space-md);
  font-size: var(--text-sm);
}

.transfer-option .option-upgrade {
  margin-top: var(--space-xs);
  font-size: var(--text-xs);
}

.transfer-groups .groups-list,
.transfer-groups .no-groups-message,
.transfer-groups .loading-groups {
  margin-top: var(--space-sm);
}

.transfer-groups .no-groups-message,
.transfer-groups .loading-groups {
  padding: var(--space-md);
  background: var(--background-alt);
  border: 1px solid var(--border-color);
}

.transfer-groups .no-groups-message p {
  margin: 0;
}

.transfer-groups .create-group-link {
  margin-top: var(--space-xs);
}

.groups-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-sm);
}

.group-item {
  display: flex;
  align-items: center;
  gap: var(--space-sm);
  cursor: pointer;
  padding: var(--space-sm);
  border-radius: var(--radius-sm);
  transition: background-color 0.2s;
}

.group-item:hover {
  background-color: var(--background-soft);
}

.group-item input {
  margin: 0;
}

.no-groups-message {
  text-align: center;
  padding: var(--space-xl);
  background: var(--background-color);
  border-radius: var(--radius-md);
  color: var(--text-muted);
}

.create-group-link {
  display: inline-flex;
  align-items: center;
  gap: var(--space-sm);
  margin-top: var(--space-md);
  color: var(--primary-color);
  font-weight: 500;
  text-decoration: none;
  transition: opacity var(--transition-fast);
}

.create-group-link:hover {
  opacity: 0.8;
}

.create-group-link svg {
  font-size: 0.8em;
}

.loading-groups {
  text-align: center;
  padding: var(--space-xl);
  background: var(--background-color);
  border-radius: var(--radius-md);
  color: var(--text-muted);
}

.rating-toggle {
  margin-top: var(--space-lg);
  padding-top: var(--space-lg);
  border-top: 1px solid var(--border-color);
}

.form-group {
  margin-bottom: var(--space-lg);
}

.form-group label {
  display: block;
  margin-bottom: var(--space-sm);
  color: var(--text-color);
  font-weight: 500;
}

.form-input {
  width: 100%;
  padding: var(--space-md);
  background: var(--background-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  font-family: inherit;
  font-size: 1rem;
  color: var(--text-color);
  transition: border-color 0.2s, box-shadow 0.2s;
  box-sizing: border-box;
}

.form-input:read-only {
  background: var(--background-alt);
  cursor: default;
}

.form-input:focus {
  outline: none;
  border-color: var(--primary-color);
  box-shadow: 0 0 0 2px var(--primary-soft);
}

.save-section {
  display: flex;
  justify-content: flex-end;
  padding: var(--space-lg) 0 0;
  margin-top: var(--space-md);
  border-top: 1px solid var(--o08);
  background: transparent;
}

.save-button {
  padding: var(--space-md) var(--space-xl);
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border: none;
  border-radius: var(--radius-md);
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.save-button:hover {
  filter: brightness(1.05);
  transform: translateY(-1px);
  box-shadow: 0 4px 12px color-mix(in srgb, var(--text) 15%, transparent);
}

/* Rating Feature Lock Styles */
.section-title {
  display: flex;
  align-items: center;
  gap: var(--space-xs);
}

.lock-icon {
  font-size: 0.875rem;
  color: var(--warning-color);
  opacity: 0.8;
}

.switch.locked {
  opacity: 0.6;
  cursor: not-allowed;
}

.slider.locked {
  cursor: not-allowed;
  background-color: var(--toggle-track-off) !important;
}

.slider.locked:before {
  background-color: var(--toggle-knob) !important;
}



</style> 