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
import { onMounted, ref } from 'vue'
import { useMCPTools } from '@/composables/useMCPTools'
import type { MCPTransportType } from '@/types/mcp'
import {
  CONNECTOR_GUIDANCE_EXAMPLE,
  CONNECTOR_GUIDANCE_HINT,
  CONNECTOR_GUIDANCE_LABEL,
} from '@/utils/mcp'
import GuidanceTextarea from '@/components/common/GuidanceTextarea.vue'
import ToggleSwitch from '@/components/common/ToggleSwitch.vue'

const props = defineProps<{
  agentId: string
}>()

const {
  agentMCPTools,
  availableMCPTools,
  isLoading,
  isLoadingAvailable,
  error,
  showCreateModal,
  showLinkModal,
  showDeleteConfirm,
  deleteReferences,
  editingToolId,
  createForm,
  transportTypes,
  mcpPresets,
  fetchAgentMCPTools,
  fetchAvailableMCPTools,
  saveMCPTool,
  startEdit,
  linkMCPTool,
  unlinkMCPTool,
  deleteMCPTool,
  testMCPTool,
  testResults,
  testingToolId,
  setMCPToolEnabled,
  switchingToolId,
  applyPreset,
  resetCreateForm,
  confirmDelete,
  cancelDelete,
  addArg,
  removeArg,
  addEnvVar,
  removeEnvVar,
  addHeader,
  removeHeader,
  isToolLinked,
  getTransportTypeInfo,
  formatDate
} = useMCPTools(props.agentId)

// Form helpers
const newArg = ref('')
const newEnvKey = ref('')
const newEnvValue = ref('')
const newHeaderKey = ref('')
const newHeaderValue = ref('')

const handleAddArg = () => {
  if (newArg.value.trim()) {
    addArg(newArg.value)
    newArg.value = ''
  }
}

const handleAddEnvVar = () => {
  if (newEnvKey.value.trim() && newEnvValue.value.trim()) {
    addEnvVar(newEnvKey.value, newEnvValue.value)
    newEnvKey.value = ''
    newEnvValue.value = ''
  }
}

const handleAddHeader = () => {
  if (newHeaderKey.value.trim() && newHeaderValue.value.trim()) {
    addHeader(newHeaderKey.value, newHeaderValue.value)
    newHeaderKey.value = ''
    newHeaderValue.value = ''
  }
}

const openCreateModal = () => {
  resetCreateForm()
  showCreateModal.value = true
}

const closeToolModal = () => {
  showCreateModal.value = false
  resetCreateForm()
}

const openLinkModal = () => {
  fetchAvailableMCPTools()
  showLinkModal.value = true
}

const handleSaveTool = async () => {
  try {
    await saveMCPTool()
  } catch (error) {
    console.error('Error saving MCP tool:', error)
  }
}

onMounted(() => {
  fetchAgentMCPTools()
})
</script>

<template>
  <div class="mcp-tools-container">
    <div class="mcp-header">
      <div class="header-content">
        <h3 class="section-title">MCP Tools</h3>
        <p class="section-description">
          Connect external tools and services to your agent using the Model Context Protocol (MCP).
          These tools extend your agent's capabilities with access to file systems, APIs, databases, and more.
        </p>
      </div>
      <div class="header-actions">
        <button class="action-button" @click="openCreateModal">
          <svg class="button-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="10"/>
            <line x1="12" y1="8" x2="12" y2="16"/>
            <line x1="8" y1="12" x2="16" y2="12"/>
          </svg>
          Create Tool
        </button>
        <button class="action-button secondary" @click="openLinkModal">
          <svg class="button-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
            <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
          </svg>
          Link Existing
        </button>
      </div>
    </div>

    <!-- Loading State -->
    <div v-if="isLoading" class="loading-state">
      <div class="loading-spinner"></div>
      <p>Loading MCP tools...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="error-state">
      <svg class="error-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="12" cy="12" r="10"/>
        <line x1="15" y1="9" x2="9" y2="15"/>
        <line x1="9" y1="9" x2="15" y2="15"/>
      </svg>
      <p>{{ error }}</p>
    </div>

    <!-- MCP Tools Grid -->
    <div v-else class="mcp-tools-grid">
      <!-- Empty State -->
      <div v-if="!agentMCPTools.length" class="empty-state">
        <div class="empty-icon">
          <span v-for="i in 4" :key="i" class="empty-icon-dot"></span>
        </div>
        <h4>No MCP Tools Connected</h4>
        <p>Connect MCP tools to extend your agent's capabilities with external services and APIs.</p>
        <button class="primary-button" @click="openCreateModal">
          Create Your First Tool
        </button>
      </div>

      <!-- Tools List -->
      <div v-else class="tools-list">
        <div v-for="tool in agentMCPTools" :key="tool.id" class="tool-card" role="group" :aria-label="tool.name">
          <div class="tool-card-row">
            <div class="tool-card-main">
              <div class="tool-badge">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"/>
                  <circle cx="12" cy="12" r="3"/>
                </svg>
              </div>
              <div class="tool-meta">
                <div class="tool-name">
                  <span class="tool-name-text">{{ tool.name }}</span>
                  <span class="transport-chip">{{ getTransportTypeInfo(tool.transport_type).label }}</span>
                </div>
                <div class="tool-desc">{{ tool.description || 'Custom MCP tool' }}</div>
              </div>
            </div>
            <div class="tool-card-actions">
              <span class="tool-status" :class="{ off: !tool.enabled }">
                <span class="status-dot"></span>{{ tool.enabled ? 'on' : 'off' }}
              </span>
              <ToggleSwitch
                :model-value="tool.enabled"
                :label="`Turn ${tool.name} ${tool.enabled ? 'off' : 'on'}`"
                :disabled="switchingToolId !== null"
                title="Applies to every agent using this connector"
                @update:model-value="setMCPToolEnabled(tool.id, $event)"
              />
              <button
                class="test-button"
                :disabled="testingToolId !== null"
                @click="testMCPTool(tool.id)"
                title="Connect to the server and list its tools"
              >
                {{ testingToolId === tool.id ? 'Testing…' : 'Test' }}
              </button>
              <button
                class="test-button"
                @click="startEdit(tool)"
                title="Edit this connector"
              >
                Edit
              </button>
              <button
                class="test-button"
                @click="unlinkMCPTool(tool.id)"
                title="Stop this agent using the connector, keeping it for other agents"
              >
                Unlink
              </button>
              <button
                class="remove-button"
                @click="confirmDelete(tool.id)"
                title="Delete the connector for the whole organization"
              >
                Delete
              </button>
            </div>
          </div>
          <div
            v-if="testResults[tool.id]"
            class="test-result"
            :class="testResults[tool.id].success ? 'test-result--ok' : 'test-result--fail'"
          >
            <template v-if="testResults[tool.id].success">
              ✓ Connected — {{ testResults[tool.id].functions.length }} tool{{ testResults[tool.id].functions.length === 1 ? '' : 's' }} available:
              {{ testResults[tool.id].functions.join(', ') }}
            </template>
            <template v-else>
              ✕ {{ testResults[tool.id].error }}
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- Create / Edit MCP Tool Modal -->
    <div v-if="showCreateModal" class="modal-overlay" @click.self="closeToolModal">
      <div class="modal-content large">
        <div class="modal-header">
          <h3>{{ editingToolId === null ? 'Create MCP tool' : 'Edit MCP tool' }}</h3>
          <button class="close-button" @click="closeToolModal">✕</button>
        </div>

        <div class="modal-body">
          <!-- Presets — a starting point for a new tool only -->
          <div v-if="editingToolId === null" class="form-section">
            <h4>Quick start presets</h4>
            <div class="presets-grid">
              <button
                v-for="preset in mcpPresets"
                :key="preset.name"
                class="preset-card"
                :class="{ selected: createForm.name === preset.name }"
                @click="applyPreset(preset)"
              >
                <h5>{{ preset.name }}</h5>
                <p>{{ preset.description }}</p>
              </button>
            </div>
          </div>

          <!-- Basic Info -->
          <div class="form-section">
            <h4>Basic information</h4>
            <div class="form-grid">
              <div class="form-group">
                <label for="tool-name">Tool name <span class="req">*</span></label>
                <input 
                  id="tool-name"
                  v-model="createForm.name" 
                  type="text" 
                  placeholder="Enter tool name"
                  required
                >
              </div>
              <div class="form-group">
                <label for="tool-description">Description</label>
                <input 
                  id="tool-description"
                  v-model="createForm.description" 
                  type="text" 
                  placeholder="What does this tool do?"
                >
                <small class="field-hint">A label for your team. The AI doesn't read this.</small>
              </div>
            </div>
            <GuidanceTextarea
              v-model="createForm.usage_guidance"
              :label="CONNECTOR_GUIDANCE_LABEL"
              :hint="CONNECTOR_GUIDANCE_HINT"
              :example="CONNECTOR_GUIDANCE_EXAMPLE"
              :rows="5"
            />
          </div>

          <!-- Transport Type -->
          <div class="form-section">
            <h4>Transport type</h4>
            <div class="transport-types">
              <label
                v-for="type in transportTypes"
                :key="type.value"
                class="transport-option"
                :class="{ 'selected': createForm.transport_type === type.value }"
              >
                <input
                  type="radio"
                  :value="type.value"
                  v-model="createForm.transport_type"
                >
                <span class="radio-circle"><span class="radio-dot"></span></span>
                <div class="transport-info">
                  <h5>{{ type.label }}</h5>
                  <p>{{ type.description }}</p>
                </div>
              </label>
            </div>
          </div>

          <!-- STDIO Configuration -->
          <div v-if="createForm.transport_type === 'stdio'" class="form-section">
            <h4>STDIO Configuration</h4>
            <div class="form-grid">
              <div class="form-group">
                <label for="command">Command *</label>
                <input 
                  id="command"
                  v-model="createForm.command" 
                  type="text" 
                  placeholder="e.g., uvx, npx, node"
                  required
                >
              </div>
            </div>

            <!-- Arguments -->
            <div class="form-group">
              <label>Arguments</label>
              <div class="input-list">
                <div class="input-add">
                  <input 
                    v-model="newArg" 
                    type="text" 
                    placeholder="Add argument"
                    @keyup.enter="handleAddArg"
                  >
                  <button type="button" @click="handleAddArg">Add</button>
                </div>
                <div v-if="createForm.args && createForm.args.length" class="list-items">
                  <div v-for="(arg, index) in createForm.args" :key="index" class="list-item">
                    <code>{{ arg }}</code>
                    <button type="button" @click="removeArg(index)" class="remove-button">×</button>
                  </div>
                </div>
              </div>
            </div>

            <!-- Environment Variables -->
            <div class="form-group">
              <label>Environment Variables</label>
              <div class="input-list">
                <div class="input-add dual">
                  <input 
                    v-model="newEnvKey" 
                    type="text" 
                    placeholder="Variable name"
                    @keyup.enter="handleAddEnvVar"
                  >
                  <input 
                    v-model="newEnvValue" 
                    type="text" 
                    placeholder="Variable value"
                    @keyup.enter="handleAddEnvVar"
                  >
                  <button type="button" @click="handleAddEnvVar">Add</button>
                </div>
                <div v-if="createForm.env_vars && Object.keys(createForm.env_vars).length" class="list-items">
                  <div v-for="(value, key) in createForm.env_vars" :key="key" class="list-item">
                    <code>{{ key }}={{ value }}</code>
                    <button type="button" @click="removeEnvVar(key)" class="remove-button">×</button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- HTTP/SSE Configuration -->
          <div v-else-if="createForm.transport_type === 'http' || createForm.transport_type === 'sse'" class="form-section">
            <h4>{{ createForm.transport_type.toUpperCase() }} Configuration</h4>
            <div class="form-grid single">
              <div class="form-group">
                <label for="url">Server URL *</label>
                <input 
                  id="url"
                  v-model="createForm.url" 
                  type="url" 
                  placeholder="https://example.com/mcp"
                  required
                >
              </div>
            </div>

            <div v-if="createForm.transport_type === 'sse'" class="form-grid">
              <div class="form-group">
                <label for="sse-timeout">SSE Read Timeout (seconds)</label>
                <input 
                  id="sse-timeout"
                  v-model.number="createForm.sse_read_timeout" 
                  type="number" 
                  min="1" 
                  max="600"
                  placeholder="60"
                >
              </div>
            </div>

            <!-- Headers -->
            <div class="form-group">
              <label>HTTP Headers</label>
              <div class="input-list">
                <div class="input-add dual">
                  <input 
                    v-model="newHeaderKey" 
                    type="text" 
                    placeholder="Header name"
                    @keyup.enter="handleAddHeader"
                  >
                  <input 
                    v-model="newHeaderValue" 
                    type="text" 
                    placeholder="Header value"
                    @keyup.enter="handleAddHeader"
                  >
                  <button type="button" @click="handleAddHeader">Add</button>
                </div>
                <div v-if="createForm.headers && Object.keys(createForm.headers).length" class="list-items">
                  <div v-for="(value, key) in createForm.headers" :key="key" class="list-item">
                    <code>{{ key }}: {{ value }}</code>
                    <button type="button" @click="removeHeader(key)" class="remove-button">×</button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Applies to every transport -->
          <div class="form-section">
            <h4>Connection</h4>
            <div class="form-grid">
              <div class="form-group">
                <label for="timeout">Timeout (seconds)</label>
                <input 
                  id="timeout"
                  v-model.number="createForm.timeout" 
                  type="number" 
                  min="1" 
                  max="300"
                  placeholder="30"
                >
                <small class="field-hint">
                  Applies to the startup handshake and to each tool call. Raise it for
                  <code>npx</code> servers that download the package on first launch.
                </small>
              </div>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <button type="button" class="secondary-button" @click="closeToolModal">
            Cancel
          </button>
          <button 
            type="button" 
            class="primary-button" 
            @click="handleSaveTool"
            :disabled="!createForm.name.trim()"
          >
            {{ editingToolId === null ? 'Create Tool' : 'Save Changes' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Link Existing Tools Modal -->
    <div v-if="showLinkModal" class="modal-overlay" @click.self="showLinkModal = false">
      <div class="modal-content">
        <div class="modal-header">
          <h3>Link existing tools</h3>
          <button class="close-button" @click="showLinkModal = false">✕</button>
        </div>

        <div class="modal-body">
          <div v-if="isLoadingAvailable" class="loading-state">
            <div class="loading-spinner"></div>
            <p>Loading available tools...</p>
          </div>

          <div v-else-if="!availableMCPTools.length" class="empty-state modal-empty">
            <p>No tools available to link. Create a new tool first.</p>
          </div>

          <div v-else class="tools-list modal-tools-list">
            <div class="list-header">
              <div class="header-cell name-cell">Tool</div>
              <div class="header-cell type-cell">Type</div>
              <div class="header-cell actions-cell">Action</div>
            </div>

            <div v-for="tool in availableMCPTools" :key="tool.id" class="tool-row">
              <div class="cell name-cell">
                <div class="tool-name">
                  <h5>{{ tool.name }} <span v-if="!tool.enabled" class="off-tag">off</span></h5>
                  <p v-if="tool.description">{{ tool.description }}</p>
                </div>
              </div>
              
              <div class="cell type-cell">
                <span class="transport-badge" :class="tool.transport_type">
                  {{ getTransportTypeInfo(tool.transport_type).label }}
                </span>
              </div>
              
              <div class="cell actions-cell">
                <button 
                  v-if="!isToolLinked(tool.id)"
                  class="link-button"
                  @click="linkMCPTool(tool.id)"
                >
                  <svg class="button-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
                    <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
                  </svg>
                  Link
                </button>
                <button 
                  v-else
                  class="unlink-button"
                  @click="unlinkMCPTool(tool.id)"
                >
                  <svg class="button-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M18 6L6 18"/>
                    <path d="M6 6l12 12"/>
                  </svg>
                  Unlink
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Delete Confirmation Modal -->
    <div v-if="showDeleteConfirm" class="modal-overlay" @click.self="cancelDelete">
      <div class="modal-content small">
        <div class="modal-header">
          <h3>Confirm Deletion</h3>
          <button class="close-button" @click="cancelDelete">✕</button>
        </div>
        
        <div class="modal-body">
          <p class="confirm-text">
            This deletes the connector for the whole organization, along with its stored
            credentials. To stop just this agent using it, close this and choose Unlink.
          </p>
          <ul
            v-if="deleteReferences && (deleteReferences.agents.length || deleteReferences.used_in_investigations)"
            class="confirm-refs"
          >
            <li v-if="deleteReferences.used_in_investigations">
              It is selected for investigations — it will be deselected.
            </li>
            <li v-if="deleteReferences.agents.length">
              Linked to {{ deleteReferences.agents.join(', ') }} — those links will be removed.
            </li>
          </ul>
        </div>
        
        <div class="modal-footer">
          <button type="button" class="secondary-button" @click="cancelDelete">
            Cancel
          </button>
          <button type="button" class="danger-button" @click="deleteMCPTool">
            Delete Connector
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.confirm-refs {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 12px;
  color: var(--muted2, var(--text-muted));
  line-height: 1.6;
}

.mcp-tools-container {
  display: flex;
  flex-direction: column;
  gap: var(--space-lg);
  max-width: 1200px;
  margin: 0 auto;
  width: 100%;
  padding: 0 var(--space-lg);
}

/* ---------- Header ---------- */
.mcp-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 24px;
  margin-bottom: 24px;
}

.header-content {
  flex: 1;
}

.section-title {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 600;
  color: var(--text);
  margin: 0 0 6px;
  line-height: 1.3;
}

.section-description {
  color: var(--muted);
  font-size: 14px;
  line-height: 1.55;
  max-width: 560px;
  margin: 0;
}

.header-actions {
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}

.action-button {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 11px 18px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border: none;
  border-radius: var(--radius-chip);
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.action-button.secondary {
  background: var(--o05);
  color: var(--text);
  border: 1px solid var(--o14);
  font-weight: 500;
}

.action-button:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}

.action-button.secondary:hover {
  filter: none;
  background: var(--o08);
}

.button-icon {
  width: 16px;
  height: 16px;
}

/* ---------- Loading / Error ---------- */
.loading-state,
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: var(--space-xl);
  text-align: center;
  color: var(--muted);
}

.loading-spinner {
  width: 40px;
  height: 40px;
  border: 3px solid var(--o10);
  border-radius: 50%;
  border-top-color: var(--accent-ink);
  animation: spin 1s linear infinite;
  margin-bottom: var(--space-md);
}

.error-icon {
  width: 48px;
  height: 48px;
  color: var(--c-coral);
  margin-bottom: var(--space-md);
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

/* ---------- Empty State ---------- */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 1.5px dashed var(--o14);
  border-radius: var(--radius-card);
  padding: 58px 30px;
  text-align: center;
}

.empty-icon {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 5px;
  margin-bottom: 16px;
}

.empty-icon-dot {
  width: 18px;
  height: 18px;
  border-radius: 4px;
  background: var(--o12);
}

.empty-state h4 {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 19px;
  color: var(--text);
  margin: 0;
}

.empty-state p {
  font-size: 14px;
  color: var(--muted);
  margin: 6px 0 20px;
  max-width: 380px;
  line-height: 1.5;
}

/* ---------- Tools List ---------- */
.tools-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.tool-card {
  background: var(--surface);
  border: 1px solid var(--o08);
  border-radius: var(--radius-lg);
  padding: 18px 22px;
  transition: border-color 0.2s ease;
}

.tool-card:hover {
  border-color: var(--o14);
}

.tool-card-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
}

.tool-card-main {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.tool-badge {
  width: 42px;
  height: 42px;
  border-radius: 11px;
  flex-shrink: 0;
  background: var(--purple-bg);
  color: var(--c-purple);
  display: flex;
  align-items: center;
  justify-content: center;
}

.tool-badge svg {
  width: 20px;
  height: 20px;
}

.tool-meta {
  min-width: 0;
}

.tool-name {
  display: flex;
  align-items: center;
  gap: 9px;
}

.tool-name-text {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 15.5px;
  color: var(--text);
}

.transport-chip {
  font-family: var(--font-mono);
  font-size: 10.5px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--o06);
  color: var(--muted);
  text-transform: uppercase;
}

.tool-desc {
  font-size: 13px;
  color: var(--muted);
  margin-top: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tool-card-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.tool-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-lime);
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--c-lime);
}

.tool-status.off {
  color: var(--muted);
}

.tool-status.off .status-dot {
  background: var(--muted);
}

.off-tag {
  margin-left: 8px;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 400;
  color: var(--muted);
}

.remove-button {
  padding: 7px 13px;
  background: transparent;
  border: 1px solid var(--coral-border);
  border-radius: 8px;
  color: var(--c-coral);
  font-family: var(--font-sans);
  font-size: 12.5px;
  cursor: pointer;
  transition: background 0.2s ease;
}

.remove-button:hover {
  background: var(--coral-bg);
}

.test-button {
  padding: 7px 13px;
  background: transparent;
  border: 1px solid var(--o12);
  border-radius: 8px;
  color: var(--text2);
  font-family: var(--font-sans);
  font-size: 12.5px;
  cursor: pointer;
  transition: background 0.2s ease;
}

.test-button:hover:not(:disabled) {
  background: var(--o05);
}

.test-button:disabled {
  opacity: 0.55;
  cursor: default;
}

.test-result {
  margin-top: 12px;
  padding: 9px 12px;
  border-radius: 9px;
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.5;
  word-break: break-word;
}

.test-result--ok {
  background: var(--teal-bg);
  border: 1px solid var(--teal-border);
  color: var(--c-teal);
}

.test-result--fail {
  background: var(--coral-bg);
  border: 1px solid var(--coral-border);
  color: var(--c-coral);
}

/* ---------- Modal Shell ---------- */
.modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: var(--scrim);
  backdrop-filter: blur(6px);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 24px;
  overflow-y: auto;
}

.modal-content {
  width: 100%;
  max-width: 520px;
  background: var(--surface);
  border: 1px solid var(--o10);
  border-radius: 22px;
  padding: 30px;
  box-shadow: 0 40px 100px -30px rgba(0, 0, 0, 0.8);
  margin: auto;
}

.modal-content.large {
  max-width: 640px;
}

.modal-content.small {
  max-width: 460px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 22px;
}

.modal-header h3 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--text);
}

.close-button {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: var(--o05);
  border: 1px solid var(--o10);
  color: var(--muted);
  cursor: pointer;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s ease;
}

.close-button:hover {
  background: var(--o08);
  color: var(--text);
}

.modal-body {
  display: flex;
  flex-direction: column;
}

.confirm-text {
  margin: 0;
  font-size: 14px;
  line-height: 1.55;
  color: var(--text3);
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 28px;
}

/* ---------- Form ---------- */
.form-section {
  margin-top: 24px;
}

.form-section:first-child {
  margin-top: 0;
}

.form-section h4 {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 15px;
  color: var(--text);
  margin: 0 0 12px;
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

/* one field on the row — don't leave it stranded at half width */
.form-grid.single {
  grid-template-columns: 1fr;
}

.form-group {
  margin-bottom: 0;
}

.form-group + .form-group,
.form-grid + .form-group,
.form-group + .input-list {
  margin-top: 14px;
}

.form-group label {
  display: block;
  font-size: 13px;
  color: var(--text3);
  margin-bottom: 8px;
  font-weight: 500;
}

.field-hint {
  display: block;
  font-size: 12.5px;
  color: var(--muted2);
  margin-top: 8px;
  line-height: 1.5;
}

.field-hint code {
  font-size: 12px;
}

.req {
  color: var(--c-coral);
}

.form-group input,
.form-group select,
.form-group textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 13px 15px;
  background: var(--bg);
  border: 1px solid var(--o12);
  border-radius: var(--radius-btn);
  color: var(--text);
  font-size: 14.5px;
  font-family: var(--font-sans);
  outline: none;
  transition: border-color 0.2s ease;
}

.form-group input::placeholder,
.form-group textarea::placeholder {
  color: var(--muted);
}

.form-group input:focus,
.form-group select:focus,
.form-group textarea:focus {
  border-color: var(--accent-border);
}

/* ---------- Presets ---------- */
.presets-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.preset-card {
  text-align: left;
  padding: 16px;
  border-radius: 14px;
  cursor: pointer;
  background: var(--bg);
  border: 1px solid var(--o10);
  font-family: var(--font-sans);
  transition: all 0.2s ease;
}

.preset-card:hover {
  border-color: var(--o16);
}

.preset-card.selected {
  background: var(--accent-bg-08);
  border-color: var(--accent-border);
}

.preset-card h5 {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 15px;
  color: var(--text);
  margin: 0;
}

.preset-card.selected h5 {
  color: var(--accent-ink);
}

.preset-card p {
  font-size: 12.5px;
  color: var(--muted);
  margin: 4px 0 0;
  line-height: 1.4;
}

/* ---------- Transport Types ---------- */
.transport-types {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.transport-option {
  display: flex;
  align-items: center;
  gap: 13px;
  text-align: left;
  padding: 15px 16px;
  border-radius: 13px;
  cursor: pointer;
  background: var(--bg);
  border: 1px solid var(--o10);
  transition: all 0.2s ease;
}

.transport-option:hover {
  border-color: var(--o16);
}

.transport-option.selected {
  background: var(--accent-bg-08);
  border-color: var(--accent-border);
}

.transport-option input[type="radio"] {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.radio-circle {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  flex-shrink: 0;
  border: 2px solid var(--o16);
  display: flex;
  align-items: center;
  justify-content: center;
  transition: border-color 0.2s ease;
}

.transport-option.selected .radio-circle {
  border-color: var(--accent-ink);
}

.radio-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent-solid);
  opacity: 0;
  transition: opacity 0.2s ease;
}

.transport-option.selected .radio-dot {
  opacity: 1;
}

.transport-info h5 {
  margin: 0;
  font-weight: 600;
  font-size: 14.5px;
  color: var(--text);
}

.transport-option.selected .transport-info h5 {
  color: var(--accent-ink);
}

.transport-info p {
  margin: 2px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}

/* ---------- Input Lists ---------- */
.input-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.input-add {
  display: flex;
  gap: 10px;
}

.input-add.dual {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 10px;
}

.input-add input {
  width: 100%;
  box-sizing: border-box;
  padding: 13px 15px;
  background: var(--bg);
  border: 1px solid var(--o12);
  border-radius: var(--radius-btn);
  color: var(--text);
  font-size: 14px;
  font-family: var(--font-sans);
  outline: none;
}

.input-add input::placeholder {
  color: var(--muted);
}

.input-add input:focus {
  border-color: var(--accent-border);
}

.input-add button {
  padding: 11px 18px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  border: none;
  border-radius: var(--radius-chip);
  cursor: pointer;
  font-weight: 600;
  font-size: 14px;
  font-family: var(--font-sans);
  white-space: nowrap;
}

.input-add button:hover {
  filter: brightness(1.08);
}

.list-items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.list-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 11px 14px;
  background: var(--bg);
  border: 1px solid var(--o08);
  border-radius: var(--radius-btn);
  gap: 10px;
}

.list-item code {
  flex: 1;
  font-family: var(--font-mono);
  font-size: 12.5px;
  color: var(--text3);
  word-break: break-all;
}

.remove-button.icon,
.list-item .remove-button {
  width: 24px;
  height: 24px;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--coral-bg);
  color: var(--c-coral);
  border: 1px solid var(--coral-border);
  border-radius: var(--radius-sm);
  cursor: pointer;
  font-weight: bold;
  font-size: 14px;
}

.list-item .remove-button:hover {
  background: var(--c-coral);
  color: var(--on-dark);
}

/* ---------- Buttons ---------- */
.primary-button,
.secondary-button,
.danger-button,
.link-button,
.unlink-button {
  padding: 13px 22px;
  border: none;
  border-radius: var(--radius-btn);
  font-weight: 600;
  font-size: 14.5px;
  font-family: var(--font-sans);
  cursor: pointer;
  transition: all 0.2s ease;
}

.primary-button {
  padding: 13px 24px;
  background: var(--accent-solid);
  color: var(--on-accent-solid);
}

.empty-state .primary-button {
  padding: 12px 22px;
  border-radius: var(--radius-btn);
}

.primary-button:hover {
  filter: brightness(1.08);
}

.primary-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.secondary-button {
  background: var(--o05);
  color: var(--text);
  border: 1px solid var(--o14);
}

.secondary-button:hover {
  background: var(--o08);
}

.danger-button {
  background: var(--c-coral);
  color: var(--on-dark);
}

.danger-button:hover {
  filter: brightness(1.08);
}

.link-button {
  background: var(--accent-solid);
  color: var(--on-accent-solid);
  min-width: 80px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  justify-content: center;
  padding: 9px 16px;
  font-size: 13px;
}

.link-button:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}

.unlink-button {
  background: transparent;
  color: var(--c-coral);
  border: 1px solid var(--coral-border);
  min-width: 80px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  justify-content: center;
  padding: 9px 16px;
  font-size: 13px;
}

.unlink-button:hover {
  background: var(--coral-bg);
  transform: translateY(-1px);
}

.link-button .button-icon,
.unlink-button .button-icon {
  width: 14px;
  height: 14px;
}

/* ---------- Modal Link/Delete list ---------- */
.modal-tools-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.modal-tools-list .list-header {
  display: none;
}

.modal-tools-list .tool-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 16px;
  background: var(--bg);
  border: 1px solid var(--o08);
  border-radius: var(--radius-lg);
}

.modal-tools-list .name-cell {
  min-width: 0;
}

.modal-tools-list .tool-name h5 {
  margin: 0;
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 14.5px;
  color: var(--text);
}

.modal-tools-list .tool-name p {
  margin: 3px 0 0;
  font-size: 13px;
  color: var(--muted);
}

.modal-tools-list .transport-badge {
  font-family: var(--font-mono);
  font-size: 10.5px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--o06);
  color: var(--muted);
  text-transform: uppercase;
}

.modal-tools-list .type-cell,
.modal-tools-list .actions-cell {
  display: flex;
  align-items: center;
}

.empty-state.modal-empty {
  border: 1.5px dashed var(--o16);
  border-radius: 14px;
  padding: 40px 24px;
}

.empty-state.modal-empty p {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
}

/* ---------- Responsive ---------- */
@media (max-width: 768px) {
  .mcp-header {
    flex-direction: column;
    gap: 18px;
    align-items: stretch;
  }

  .header-actions {
    flex-wrap: wrap;
  }

  .tool-card-row {
    flex-direction: column;
    align-items: flex-start;
  }

  .tool-card-actions {
    width: 100%;
    flex-wrap: wrap;
    gap: 10px;
  }

  .form-grid {
    grid-template-columns: 1fr;
  }

  .presets-grid {
    grid-template-columns: 1fr;
  }

  .input-add.dual {
    grid-template-columns: 1fr;
  }

  .modal-overlay {
    padding: 16px;
  }

  .modal-content {
    padding: 22px;
  }
}

@media (max-width: 480px) {
  .mcp-tools-container {
    padding: 0 var(--space-md);
  }

  .modal-footer {
    flex-direction: column-reverse;
    gap: 10px;
  }

  .modal-footer button {
    width: 100%;
  }
}
</style>
