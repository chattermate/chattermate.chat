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

import { computed, onMounted, ref, watch, type Ref } from 'vue'
import type { ChannelAccount } from '@/services/channels'
import { agentService } from '@/services/agent'
import type { Agent } from '@/types/agent'

/** The agent picker of a channel's connect dialog. It shows the agent that
 *  answers the account: the server gives a new account the organization's
 *  default agent, so the picker follows that one once it connects. */
export function useChannelAgentPicker(account: Ref<ChannelAccount | null>) {
  const agents = ref<Agent[]>([])
  const selectedAgentId = ref('')
  // An account an agent already answers is done; one without can be left for now
  const leaveLabel = computed(() => (account.value?.agent_id ? 'Done' : 'Skip for now'))

  watch(() => account.value?.agent_id, (agentId) => {
    if (agentId) selectedAgentId.value = String(agentId)
  })

  onMounted(async () => {
    try {
      agents.value = await agentService.getOrganizationAgents()
      selectedAgentId.value = String(account.value?.agent_id || agents.value[0]?.id || '')
    } catch (error) {
      console.error('Error loading agents:', error)
    }
  })

  return { agents, selectedAgentId, leaveLabel }
}
