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

// The knowledge calls a channel dialog makes for its agent (AgentKnowledgeNotice),
// answered as an agent with one source. Unmocked, they hit the network and log
// after the test file has finished. Use: vi.mock('@/services/knowledge', () => import(<this file>))
import { vi } from 'vitest'

export const knowledgeService = {
  getKnowledgeByAgent: vi.fn().mockResolvedValue({ knowledge: [], pagination: { total: 1 } }),
  getAgentQueueItems: vi.fn().mockResolvedValue({ queue_items: [] }),
}
