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

import api from './api'
import type { AgentCustomization, Agent, AgentUpdate } from '@/types/agent'
import { agentStorage } from '@/utils/storage'
import { isEmbeddedShopify } from '@/utils/shopifyEmbed'

// Inside the Shopify admin the same routes are served under a /shopify suffix,
// authenticated by the session token instead of the dashboard login.
function agentEndpoint(path: string): string {
  return isEmbeddedShopify() ? `${path}/shopify` : path
}

/** What deleting an agent takes with it */
export interface AgentRemovalImpact {
  widgets: number
  channels: number
  workflows: number
}

export const agentService = {
  /**
   * Names of the org's AI agents, for the inbox filter.
   *
   * Not getOrganizationAgents: that needs manage_agents and returns each
   * agent's instructions and guardrail prompt. Filtering needs a name.
   */
  async getAgentRoster(): Promise<Array<{ id: string; name: string; display_name: string | null }>> {
    const response = await api.get('/agent/roster')
    return response.data
  },

  /** The channels each agent is connected to besides the website chat, by agent id. */
  async getAgentChannels(): Promise<Record<string, string[]>> {
    const response = await api.get('/agent/channels')
    return response.data
  },

  async getOrganizationAgents(): Promise<Agent[]> {
    const endpoint = agentEndpoint('/agent/list')
    const response = await api.get(endpoint)
    // Store agents in local storage
    agentStorage.setAgents(response.data)
    return response.data
  },

  async createAgent(data: {
    name: string;
    display_name: string;
    agent_type: string;
    instructions: string[];
    is_active: boolean;
    use_workflow?: boolean;
  }): Promise<Agent> {
    const response = await api.post('/agent', data)
    
    // Update agent in local storage
    const agents = agentStorage.getAgents()
    agents.push(response.data)
    agentStorage.setAgents(agents)
    
    return response.data
  },

  async updateAgent(
    agentId: string,
    data: AgentUpdate
  ): Promise<Agent> {
    const endpoint = agentEndpoint(`/agent/${agentId}`)
    const response = await api.put(endpoint, data)
    // Update agent in local storage
    agentStorage.updateAgent(response.data)
    return response.data
  },

  async updateCustomization(
    agentId: string,
    customization: AgentCustomization,
  ): Promise<AgentCustomization> {
    const endpoint = agentEndpoint(`/agent/${agentId}/customization`)
    const response = await api.post(endpoint, customization)

    // Update agent customization in local storage
    const agents = agentStorage.getAgents()
    const agent = agents.find((a) => a.id === agentId)
    if (agent) {
      agent.customization = response.data
      agentStorage.updateAgent(agent)

      // Update active agent if it's the same one
      const activeAgent = agentStorage.getActiveAgent()
      if (activeAgent && activeAgent.id === agentId) {
        agentStorage.setActiveAgent(agent)
      }
    }

    return response.data
  },

  async uploadLauncherLogo(agentId: string, file: File): Promise<AgentCustomization> {
    const formData = new FormData()
    formData.append('logo', file)
    const response = await api.post(agentEndpoint(`/agent/${agentId}/customization/logo`), formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return response.data
  },

  async removeLauncherLogo(agentId: string): Promise<AgentCustomization> {
    const response = await api.delete(agentEndpoint(`/agent/${agentId}/customization/logo`))
    return response.data
  },

  async uploadAgentPhoto(agentId: string, file: File): Promise<AgentCustomization> {
    const formData = new FormData()
    formData.append('photo', file)
    const endpoint = agentEndpoint(`/agent/${agentId}/customization/photo`)
    const response = await api.post(endpoint, formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })

    // Update agent customization in local storage
    const agents = agentStorage.getAgents()
    const agent = agents.find((a) => a.id === agentId)
    if (agent) {
      agent.customization = response.data
      agentStorage.updateAgent(agent)

      // Update active agent if it's the same one
      const activeAgent = agentStorage.getActiveAgent()
      if (activeAgent && activeAgent.id === agentId) {
        agentStorage.setActiveAgent(agent)
      }
    }

    return response.data
  },

  async updateAgentGroups(agentId: string, groupIds: string[]): Promise<Agent> {
    const response = await api.put(`/agent/${agentId}/groups`, groupIds)
    return response.data
  },

  /** A copy under a free "(copy)" name; widgets, channels and workflows stay with the original. */
  async duplicateAgent(agentId: string): Promise<Agent> {
    const response = await api.post(`/agent/${agentId}/duplicate`)
    agentStorage.setAgents([...agentStorage.getAgents(), response.data])
    return response.data
  },

  /** What deleting the agent takes with it, for the confirm dialog. */
  async getRemovalImpact(agentId: string): Promise<AgentRemovalImpact> {
    const response = await api.get(`/agent/${agentId}/removal-impact`)
    return response.data
  },

  /** Deletes the agent for good, with its widgets and workflows. */
  async deleteAgent(agentId: string): Promise<void> {
    await api.delete(`/agent/${agentId}`)
    agentStorage.setAgents(agentStorage.getAgents().filter(a => a.id !== agentId))
  },

  async getAgentById(agentId: string): Promise<Agent> {
    const endpoint = agentEndpoint(`/agent/${agentId}`)
    const response = await api.get(endpoint)
    return response.data
  },
  
  /** The shipped guardrail rule with {org} filled in, shown as editable starting text. */
  async getGuardrailDefault(): Promise<string> {
    const response = await api.get('/agent/guardrail-default')
    return response.data?.prompt ?? ''
  },

  /** What an Offline agent sends when it has no text of its own. */
  async getOfflineMessageDefault(): Promise<string> {
    const response = await api.get('/agent/offline-message-default')
    return response.data?.message ?? ''
  },

  /** What a channel customer is told when a teammate joins, by default. */
  async getHandoverMessageDefault(): Promise<string> {
    const response = await api.get('/agent/handover-message-default')
    return response.data?.message ?? ''
  },

  /** Who gets a handed-over chat when the agent has no group, or nobody is in it. */
  async getHandoverFallback(): Promise<string[]> {
    const response = await api.get('/agent/handover-fallback')
    return response.data?.names ?? []
  },

  async generateInstructions(prompt: string, existingInstructions?: string[]): Promise<string[]> {
    const response = await api.post('/agent/generate-instructions', {
        prompt,
        existing_instructions: existingInstructions 
    })
    return response.data
  }
}
