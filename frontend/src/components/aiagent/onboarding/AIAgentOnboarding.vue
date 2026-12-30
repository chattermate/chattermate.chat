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
import { computed, nextTick, onMounted, ref } from 'vue'
import { userService } from '@/services/user'
import { agentService } from '@/services/agent'
import { widgetService } from '@/services/widget'
import { useOnboardingState, type OnboardingStepIndex } from '@/composables/useOnboardingState'
import { useEnterpriseFeatures } from '@/composables/useEnterpriseFeatures'
import { learnSignupSite } from '@/utils/learnSignupSite'
import type { Agent } from '@/types/agent'
import StepCreate from './steps/StepCreate.vue'
import StepTeach from './steps/StepTeach.vue'
import StepTest from './steps/StepTest.vue'
import StepLaunch from './steps/StepLaunch.vue'

const emit = defineEmits<{
  // user finished the wizard or skipped — parent refreshes agents and renders the list
  (e: 'complete'): void
}>()

const onboarding = useOnboardingState()
const { loadModule, moduleImports, enterpriseComponent } = useEnterpriseFeatures()
// The hosted setup assistant beside the wizard; renders nothing in open source.
const SetupAssistant = enterpriseComponent(moduleImports.setupAssistant)

// The wizard step to reopen at for each server-side stage
const WIZARD_STEP_FOR: Record<string, OnboardingStepIndex> = {
  create: 0, teach: 1, test: 2, launch: 3, live: 3,
}

/** Where the server says the org is, when the enterprise module tracks it. */
const serverProgress = async () => {
  try {
    const module = await loadModule(moduleImports.setupService)
    return (await module?.setupService?.getProgress()) ?? null
  } catch (err) {
    console.error('Failed to load setup progress:', err)
    return null
  }
}

/**
 * This browser's run if it has one, else where the server says the org is
 * (enterprise module only): another device, cleared storage, a link.
 */
const resumePoint = async () => {
  const record = onboarding.get(orgId)
  if (record.agentId) return record
  const server = await serverProgress()
  if (!server?.agent_id || !(server.step in WIZARD_STEP_FOR)) return record
  const step = WIZARD_STEP_FOR[server.step]
  // Reaching a step means the ones before it are done, or Finish would leave
  // the resume banner up.
  return onboarding.patch(orgId, {
    agentId: server.agent_id,
    widgetId: server.widget_id,
    currentStep: step,
    completedSteps: Array.from({ length: step }, (_, i) => i),
  })
}

const orgId = userService.getCurrentUser()?.organization_id || ''
const steps = ['Create', 'Teach', 'Try', 'Go live']

const currentStep = ref<OnboardingStepIndex>(0)
const agentId = ref<string | null>(null)
const agentName = ref<string>('')
const agentType = ref<string>('customer_support')
const widgetId = ref<string | null>(null)
// The agent created in this run — so returning to Create edits it instead of
// creating a duplicate.
const createdAgent = ref<Agent | null>(null)

onMounted(async () => {
  // Resume an in-progress run, from this browser or from the server
  const record = await resumePoint()
  agentId.value = record.agentId
  agentName.value = record.agentName || ''
  widgetId.value = record.widgetId
  // Can't resume past Create without an agent
  currentStep.value = record.agentId ? record.currentStep : 0
  // Restore the agent so Create can prefill + update on a resumed run
  if (record.agentId) {
    try {
      createdAgent.value = await agentService.getAgentById(record.agentId)
      agentType.value = createdAgent.value?.agent_type || agentType.value
      agentName.value = agentName.value || createdAgent.value?.display_name || createdAgent.value?.name || ''
    } catch (err) {
      // The stored agent no longer exists (e.g. deleted) — start the run fresh
      // instead of leaving later steps pointing at a dead agent id.
      console.error('Failed to load onboarding agent, restarting:', err)
      createdAgent.value = null
      agentId.value = null
      currentStep.value = 0
      onboarding.patch(orgId, { agentId: null, widgetId: null, currentStep: 0, completedSteps: [] })
    }
  }
})

// Steps picked by hand, so a slow setup knows if they moved meanwhile
let handMoves = 0
const goTo = (step: OnboardingStepIndex) => {
  handMoves += 1
  followAssistant.value = false
  followSignupSite.value = false
  currentStep.value = step
  onboarding.goTo(orgId, step)
}

const handleWidgetCreated = (id: string) => {
  widgetId.value = id
  onboarding.patch(orgId, { widgetId: id })
}

// The widget exists from the start, not only once they reach Test: someone
// who stops at Teach can still be sent their install code. Test creates it
// if this failed.
const ensureWidget = async (agent: Agent) => {
  if (widgetId.value) return
  try {
    handleWidgetCreated((await widgetService.createAgentWidget(agent.id, agentName.value)).id)
  } catch (err) {
    console.error('Failed to create the widget with the agent:', err)
  }
}

// A new agent's widget and first source are on their way.
const settingUp = ref(false)
const handleCreated = async (agent: Agent) => {
  // Saving Create again for the same agent must not re-add a removed website.
  const isNew = agentId.value !== agent.id
  settingUp.value = isNew
  createdAgent.value = agent
  agentId.value = agent.id
  agentName.value = agent.display_name || agent.name
  agentType.value = agent.agent_type
  // Recorded before anything is awaited: a reload meanwhile resumes at Teach.
  onboarding.patch(orgId, {
    agentId: agent.id,
    agentName: agentName.value,
    currentStep: 1,
    completedSteps: [0],
  })
  const handMovesBefore = handMoves
  // Sent before Teach opens, so it opens on the site being read.
  const [, sent] = await Promise.all([ensureWidget(agent), isNew ? learnSignupSite(orgId, agent.id) : false])
  if (isNew) onboarding.patch(orgId, { signupSiteOffered: sent })
  // We started the reading for them, as the assistant would have: Teach moves
  // on to Try by itself once the first pages are in - unless they picked a
  // step by hand meanwhile.
  if (sent && handMoves === handMovesBefore) followSignupSite.value = true
  settingUp.value = false
  // Saving Create moves on; nothing else that happened meanwhile is undone
  if (currentStep.value === 0) currentStep.value = 1
}

const completeAndAdvance = (step: OnboardingStepIndex, next: OnboardingStepIndex) => {
  onboarding.completeStep(orgId, step, next)
  currentStep.value = next
}

// The assistant's names for the steps, and back.
const STEP_KEYS = ['create', 'teach', 'test', 'launch'] as const
type StepKey = typeof STEP_KEYS[number]
const stepKey = computed<StepKey>(() => STEP_KEYS[currentStep.value])

// Bumped when the assistant changed something the open step shows, so it
// reloads with the new values. Only then: a reload drops what is being typed.
const refreshKey = ref(0)
// The assistant taught the agent from Teach, so Teach moves on when it's done.
// Coming back to the step by hand ends that.
const followAssistant = ref(false)
// The site given at signup is being read for them: followed the same way,
// until it can't be read - what they add instead is theirs to move on from.
const followSignupSite = ref(false)
const AREAS_SHOWN: Record<StepKey, string[]> = {
  create: ['agent', 'look'], teach: ['knowledge'], test: ['agent', 'look'], launch: ['widget'],
}
const handleAssistantChange = async (area: string) => {
  if (!AREAS_SHOWN[stepKey.value].includes(area)) return
  if (area === 'knowledge') followAssistant.value = true
  if (agentId.value) {
    try {
      createdAgent.value = await agentService.getAgentById(agentId.value)
    } catch (err) {
      console.error('Failed to reload the agent after the assistant changed it:', err)
    }
  }
  refreshKey.value += 1
}

const handleAssistantStep = (key: StepKey) => {
  const index = STEP_KEYS.indexOf(key) as OnboardingStepIndex
  if (index > 0 && (!agentId.value || settingUp.value)) return
  // Moving on counts the same as each passed step's own button; going back
  // finishes nothing.
  if (index > currentStep.value) {
    followAssistant.value = false
    followSignupSite.value = false
    const from = currentStep.value
    for (let step = from; step < index; step++) {
      completeAndAdvance(step as OnboardingStepIndex, index)
    }
    return
  }
  goTo(index)
}

const handleSkip = () => {
  onboarding.skip(orgId)
  emit('complete')
}

// Finish tells the setup assistant first (it records the journey as done and
// stays for the help button), then the wizard goes.
const finished = ref(false)
const handleFinish = async () => {
  onboarding.completeStep(orgId, 3)
  finished.value = true
  await nextTick()
  emit('complete')
}
</script>

<template>
  <div class="onboarding">
    <header class="onb-header">
      <h1 class="onb-title">Let's get your first agent live</h1>
      <p class="onb-sub">Four quick steps. No code, no model setup — we'll handle the AI.</p>
    </header>

    <!-- Stepper -->
    <ol class="stepper" aria-label="Setup progress">
      <li
        v-for="(label, i) in steps"
        :key="label"
        class="stepper-item"
        :class="{
          active: currentStep === i,
          done: currentStep > i,
        }"
      >
        <span class="stepper-dot">
          <template v-if="currentStep > i">✓</template>
          <template v-else>{{ i + 1 }}</template>
        </span>
        <span class="stepper-label">{{ label }}</span>
        <span v-if="i < steps.length - 1" class="stepper-line" aria-hidden="true"></span>
      </li>
    </ol>

    <!-- Active step -->
    <div class="onb-card">
      <StepCreate
        v-if="currentStep === 0"
        :key="(createdAgent ? createdAgent.id : 'new') + refreshKey"
        :organization-id="orgId"
        :existing-agent="createdAgent"
        :setting-up="settingUp"
        @created="handleCreated"
        @skip="handleSkip"
      />
      <StepTeach
        v-else-if="currentStep === 1 && agentId"
        :key="'teach' + refreshKey"
        :agent-id="agentId"
        :organization-id="orgId"
        :follow-assistant="followAssistant || followSignupSite"
        @site-failed="followSignupSite = false"
        @next="completeAndAdvance(1, 2)"
        @back="goTo(0)"
      />
      <StepTest
        v-else-if="currentStep === 2 && agentId"
        :key="'test' + refreshKey"
        :agent-id="agentId"
        :agent-name="agentName"
        :widget-id="widgetId"
        :customization="createdAgent?.customization"
        @widget-created="handleWidgetCreated"
        @next="completeAndAdvance(2, 3)"
        @back="goTo(1)"
      />
      <StepLaunch
        v-else-if="currentStep === 3"
        :key="'launch' + refreshKey"
        :widget-id="widgetId"
        :agent-type="agentType"
        @finish="handleFinish"
        @back="goTo(2)"
      />
    </div>

    <SetupAssistant
      :step="stepKey"
      :agent-id="agentId"
      :widget-id="widgetId"
      :org-id="orgId"
      :finished="finished"
      @agent-created="handleCreated"
      @widget-created="handleWidgetCreated"
      @changed="handleAssistantChange"
      @go-to-step="handleAssistantStep"
    />
  </div>
</template>

<style scoped>
.onboarding {
  max-width: 920px;
  margin: 0 auto;
  padding: 8px 0 40px;
}

.onb-header {
  text-align: center;
  margin-bottom: 30px;
}

.onb-title {
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 32px;
  letter-spacing: -0.03em;
  margin: 0 0 8px;
  color: var(--text);
}

.onb-sub {
  font-size: 16px;
  color: var(--muted);
  margin: 0;
}

.stepper {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 0 0 34px;
  padding: 0;
}

.stepper-item {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
}

.stepper-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: 50%;
  border: 1.5px solid var(--o14);
  background: var(--surface);
  color: var(--muted2);
  font-size: 13px;
  font-weight: 600;
  font-family: var(--font-mono);
  transition: var(--transition-fast);
}

.stepper-item.active .stepper-dot {
  background: var(--accent-solid);
  border-color: var(--accent-ink);
  color: var(--on-accent-solid);
}

.stepper-item.done .stepper-dot {
  background: var(--accent-bg-12);
  border-color: var(--accent-border);
  color: var(--accent-ink);
}

.stepper-label {
  font-size: 14.5px;
  font-weight: 500;
  color: var(--muted);
  white-space: nowrap;
}

.stepper-item.active .stepper-label {
  color: var(--text);
}

.stepper-line {
  flex: 1;
  height: 1px;
  background: var(--o12);
  margin: 0 4px;
}

.onb-card {
  background: var(--surface);
  border: 1px solid var(--o08);
  border-radius: var(--radius-card);
  padding: 34px;
}

@media (max-width: 640px) {
  .stepper-label {
    display: none;
  }
}
</style>
