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

import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { isKnowledgeSourceLimit, showPlanLimitError } from '@/utils/planLimitToast'
import { sourceLabel } from '@/utils/knowledgeSourceLabel'
import type {
  KnowledgeItem,
  KnowledgeLinkedAgent,
  KnowledgePage,
  KnowledgeSubPage,
  QueueItem,
} from '@/types/knowledge'
import { knowledgeService } from '@/services/knowledge'
import { basePageId, groupChunksIntoPages, titleFromId } from '@/utils/knowledgePages'

export type ExplorerMode = 'agent' | 'org'
export type SourceStatus = 'queued' | 'crawling' | 'synced' | 'error'

// How far a website crawl may follow links from the URL it starts at.
// 'page' indexes only that URL; the rest map to the backend's crawl scopes.
export type CrawlScope = 'page' | 'path' | 'host' | 'domain'

// What the add-source modal submits; discriminated by `type`. `agentId` is the
// agent picked on the org page; the agent tab always adds to its own agent.
export type AddSourcePayload = (
  | { type: 'website'; url: string; scope: CrawlScope }
  | { type: 'sitemap'; url: string }
  | { type: 'pdf'; files: File[] }
  | { type: 'text'; title: string; content: string }
) & { agentId?: string }

/** A knowledge source enriched with lazily-loaded, grouped sub-page content. */
export interface ExplorerSource {
  id: number
  // The backend's key for the source (its URL or file); matches queue items
  name: string
  // What it is called on screen
  label: string
  type: string
  // Agents this source is linked to (for the "Used by" chips).
  agents: KnowledgeLinkedAgent[]
  pageStubs: KnowledgePage[]
  expanded: boolean
  loadingContent: boolean
  contentError: string | null
  pages: KnowledgeSubPage[] | null
  // True for a placeholder built from an in-flight queue item that has not yet
  // produced a real Knowledge source (id is the negated queue-item id).
  queued?: boolean
  // Status carried from the queue item for a placeholder (its display name may
  // differ from the queue `source`, so it can't be re-derived by name lookup).
  queuedStatus?: SourceStatus
  // Failure reason for a failed queue item (e.g. blocked by bot protection).
  queuedError?: string | null
}

const POLL_INTERVAL_MS = 10000

/**
 * State engine for the master-detail knowledge explorer, shared by the
 * agent-editor tab (`mode: 'agent'`) and the dedicated knowledge page
 * (`mode: 'org'`). Source list is fetched eagerly; each source's sub-page
 * content is grouped from its chunks lazily on first expand/selection.
 */
export function useKnowledgeExplorer(
  mode: ExplorerMode,
  agentId: string | undefined,
  organizationId: string,
) {
  const sources = ref<ExplorerSource[]>([])
  const queueItems = ref<QueueItem[]>([])
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  const query = ref('')

  const selectedSourceId = ref<number | null>(null)
  const selectedPageId = ref<string | null>(null)

  const editing = ref(false)
  const isAddingPage = ref(false)
  const draftTitle = ref('')
  const draftContent = ref('')
  const draftUrl = ref('')
  const isSaving = ref(false)
  const isDeleting = ref(false)

  let pollTimer: ReturnType<typeof setInterval> | null = null
  // Source names that were crawling on the previous poll tick, so we can force a
  // final content refresh once a crawl finishes.
  let crawlingNames = new Set<string>()
  // Queue-item ids seen on the previous tick, so we detect a crawl finishing
  // (an item leaving the queue) even if it was never observed as active.
  let lastQueueIds = new Set<number>()

  const queueIds = () => new Set(queueItems.value.map((q) => q.id))
  const activeCrawlNames = () =>
    new Set(
      queueItems.value
        .filter((q) => q.status === 'pending' || q.status === 'processing')
        .map((q) => q.source),
    )
  const setsDiffer = (a: Set<number>, b: Set<number>) =>
    a.size !== b.size || [...a].some((id) => !b.has(id))

  const findSource = (id: number) => sources.value.find((s) => s.id === id)

  const toExplorerSource = (item: KnowledgeItem): ExplorerSource => ({
    id: item.id,
    name: item.name,
    label: sourceLabel(item.name),
    type: item.type,
    agents: item.agents || [],
    pageStubs: item.pages || [],
    expanded: false,
    loadingContent: false,
    contentError: null,
    pages: null,
  })

  // Sources the server has in all; more than one page holds means the list is partial
  const sourceTotal = ref(0)

  // `background` refetches (from the crawl poll) skip the loading flag so any
  // bound spinner doesn't flicker every tick.
  const fetchSources = async (background = false) => {
    if (!background) isLoading.value = true
    error.value = null
    try {
      const response =
        mode === 'agent' && agentId
          ? await knowledgeService.getKnowledgeByAgent(agentId, 1, 100)
          : await knowledgeService.getKnowledgeByOrganization(organizationId, 1, 100)

      const items: KnowledgeItem[] = response.knowledge || []
      sourceTotal.value = response.pagination?.total ?? items.length
      // Preserve expand/loaded state across refreshes so a running crawl poll
      // does not collapse the tree or drop already-fetched content.
      const previous = new Map(sources.value.map((s) => [s.id, s]))
      sources.value = items.map((item) => {
        const prev = previous.get(item.id)
        const next = toExplorerSource(item)
        if (prev) {
          next.expanded = prev.expanded
          next.pages = prev.pages
        }
        return next
      })
    } catch (err) {
      console.error('Failed to load knowledge sources:', err)
      error.value = 'Failed to load knowledge sources'
    } finally {
      if (!background) isLoading.value = false
    }
  }

  const fetchQueue = async () => {
    try {
      const response =
        mode === 'agent' && agentId
          ? await knowledgeService.getAgentQueueItems(agentId)
          : await knowledgeService.getOrgQueueItems(organizationId)
      queueItems.value = response.queue_items || []
    } catch (err) {
      console.error('Failed to load knowledge queue:', err)
    }
  }

  // A queue item's source_type ('website' | 'pdf_url' | 'pdf_file') mapped to the
  // tree's source-kind glyph.
  const queueKind = (sourceType: string): string => {
    if (sourceType.includes('pdf')) return 'pdf'
    if (sourceType.includes('site')) return 'sitemap'
    if (sourceType.includes('web')) return 'web'
    return 'custom'
  }

  // A queue item's `source` is a URL for websites but an internal temp path or
  // S3 signed URL for PDFs — show a readable filename for the placeholder.
  const queueSourceName = (item: QueueItem): string => {
    if (!item.source_type.includes('pdf')) return item.source
    const path = item.source.split(/[?#]/)[0]
    const base = decodeURIComponent(path.slice(path.lastIndexOf('/') + 1))
      .replace(/\.[^.]+$/, '') // drop extension
      .replace(/^[0-9a-f-]{8,}[_-]/i, '') // drop a leading uuid_ prefix
    return base || item.source
  }

  const queueStatusToSource = (status: string): SourceStatus =>
    status === 'failed' ? 'error' : status === 'processing' ? 'crawling' : 'queued'

  // Placeholder source for an in-flight queue item (negative id = queue-item id).
  const toSyntheticSource = (item: QueueItem): ExplorerSource => ({
    id: -item.id,
    name: queueSourceName(item),
    label: sourceLabel(queueSourceName(item)),
    type: queueKind(item.source_type),
    agents: [],
    pageStubs: [],
    expanded: false,
    loadingContent: false,
    contentError: null,
    pages: [],
    queued: true,
    queuedStatus: queueStatusToSource(item.status),
    queuedError: item.status === 'failed' ? item.error ?? null : null,
  })

  // Real sources plus a placeholder for every in-flight queue item that has not
  // yet produced a real source — so a just-queued crawl shows immediately and is
  // replaced by the real source once indexing completes and the poll refetches.
  const allSources = computed<ExplorerSource[]>(() => {
    const realNames = new Set(sources.value.map((s) => s.name))
    const seen = new Set<string>()
    const placeholders: ExplorerSource[] = []
    for (const item of queueItems.value) {
      if (realNames.has(item.source) || seen.has(item.source)) continue
      seen.add(item.source)
      placeholders.push(toSyntheticSource(item))
    }
    return [...placeholders, ...sources.value]
  })

  // Resolve the source by id on every mutation. A concurrent (poll-driven)
  // fetchSources() replaces the objects in `sources.value`, so writing to the
  // originally-captured `source` would be lost — always re-find the live one.
  const loadSourceContent = async (sourceId: number, force = false) => {
    const source = findSource(sourceId)
    if (!source || source.loadingContent) return
    if (source.pages && !force) return
    source.loadingContent = true
    source.contentError = null
    try {
      const content = await knowledgeService.getKnowledgeContent(sourceId)
      const pages = groupChunksIntoPages(content.chunks || [])
      const live = findSource(sourceId)
      if (live) live.pages = pages
    } catch (err) {
      console.error(`Failed to load content for source ${sourceId}:`, err)
      const live = findSource(sourceId)
      if (live) {
        live.contentError = 'Failed to load pages'
        live.pages = []
      }
    } finally {
      const live = findSource(sourceId)
      if (live) live.loadingContent = false
    }
  }

  const toggleSource = async (source: ExplorerSource) => {
    source.expanded = !source.expanded
    if (source.expanded && source.pages === null) {
      await loadSourceContent(source.id)
    }
  }

  const selectPage = async (source: ExplorerSource, pageId: string) => {
    selectedSourceId.value = source.id
    selectedPageId.value = pageId
    editing.value = false
    isAddingPage.value = false
    if (source.pages === null) {
      await loadSourceContent(source.id)
    }
  }

  const selectedSource = computed(
    () => sources.value.find((s) => s.id === selectedSourceId.value) ?? null,
  )

  const selectedPage = computed<KnowledgeSubPage | null>(() => {
    const source = selectedSource.value
    if (!source || !source.pages || selectedPageId.value === null) return null
    return source.pages.find((p) => p.page_id === selectedPageId.value) ?? null
  })

  // The queue row behind a source: a placeholder by its id (its display name
  // may differ from the queue source), a real source by name.
  const queueItemOf = (source: ExplorerSource): QueueItem | undefined =>
    source.queued
      ? queueItems.value.find((q) => q.id === -source.id)
      : queueItems.value.find((q) => q.source === source.name)

  const sourceStatus = (source: ExplorerSource): SourceStatus => {
    // Placeholders carry their own status (their display name differs from the
    // queue source, so a name lookup wouldn't find the item).
    if (source.queued) return source.queuedStatus ?? 'queued'
    const item = queueItemOf(source)
    if (item?.status === 'failed') return 'error'
    if (item?.status === 'processing') return 'crawling'
    if (item?.status === 'pending') return 'queued'
    return 'synced'
  }

  // Pages a source has stored so far while it is still being read; 0 otherwise.
  // Read from the queue row, which the worker bumps after every stored page.
  const pagesSoFar = (source: ExplorerSource): number => {
    if (sourceStatus(source) !== 'crawling') return 0
    return queueItemOf(source)?.pages_learned ?? 0
  }

  // Page rows for the tree: grouped pages once loaded, else lightweight stubs.
  const pageRows = (source: ExplorerSource) => {
    if (source.pages) {
      return source.pages.map((p) => ({
        page_id: p.page_id,
        title: p.title,
        words: p.word_count,
      }))
    }
    return source.pageStubs.map((stub: KnowledgePage) => ({
      page_id: stub.subpage,
      title: titleFromId(stub.subpage),
      words: null as number | null,
    }))
  }

  const normalizedQuery = computed(() => query.value.trim().toLowerCase())

  const filteredSources = computed(() => {
    const q = normalizedQuery.value
    if (!q) return allSources.value
    return allSources.value.filter((source) => {
      if (source.label.toLowerCase().includes(q)) return true
      const rows = pageRows(source)
      return rows.some((r) => r.title.toLowerCase().includes(q) || r.page_id.toLowerCase().includes(q))
    })
  })

  const startEdit = () => {
    const page = selectedPage.value
    if (!page) return
    draftTitle.value = page.title
    draftContent.value = page.content
    isAddingPage.value = false
    editing.value = true
  }

  // Open the editor with empty fields to add a new sub-page to `source`.
  const startAddPage = async (source: ExplorerSource) => {
    if (source.queued) return
    selectedSourceId.value = source.id
    selectedPageId.value = null
    draftTitle.value = ''
    draftContent.value = ''
    draftUrl.value = ''
    isAddingPage.value = true
    editing.value = true
    source.expanded = true
    if (source.pages === null) await loadSourceContent(source.id)
  }

  const cancelEdit = () => {
    editing.value = false
    isAddingPage.value = false
  }

  const addNewPage = async (source: ExplorerSource) => {
    const title = draftTitle.value.trim()
    const content = draftContent.value.trim()
    if (!title) {
      error.value = 'Give the sub-page a title'
      toast.error('Give the sub-page a title')
      return
    }
    if (!content) {
      error.value = 'Sub-page content cannot be empty'
      return
    }
    isSaving.value = true
    error.value = null
    try {
      await knowledgeService.addSubpage(source.id, title, content, draftUrl.value.trim() || undefined)
      await loadSourceContent(source.id, true)
      selectedPageId.value = basePageId(title)
      isAddingPage.value = false
      editing.value = false
      toast.success('Sub-page added')
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to add sub-page'
      console.error('Failed to add sub-page:', err)
      error.value = msg
      void showPlanLimitError('Could not add sub-page', msg)
    } finally {
      isSaving.value = false
    }
  }

  const savePage = async () => {
    const source = selectedSource.value
    if (!source) return
    if (isAddingPage.value) return addNewPage(source)

    const page = selectedPage.value
    if (!page) return
    const content = draftContent.value.trim()
    if (!content) {
      error.value = 'Page content cannot be empty'
      return
    }
    isSaving.value = true
    error.value = null
    try {
      await knowledgeService.updatePage(source.id, page.page_id, content, draftTitle.value.trim())
      await loadSourceContent(source.id, true)
      editing.value = false
    } catch (err: unknown) {
      console.error('Failed to save page:', err)
      error.value = err instanceof Error ? err.message : 'Failed to save page'
    } finally {
      isSaving.value = false
    }
  }

  const deletePage = async () => {
    const source = selectedSource.value
    const page = selectedPage.value
    if (!source || !page) return
    isDeleting.value = true
    error.value = null
    try {
      await knowledgeService.deletePage(source.id, page.page_id)
      selectedPageId.value = null
      await loadSourceContent(source.id, true)
    } catch (err: unknown) {
      console.error('Failed to delete page:', err)
      error.value = err instanceof Error ? err.message : 'Failed to delete page'
    } finally {
      isDeleting.value = false
    }
  }

  const deleteSource = async (source: ExplorerSource) => {
    isDeleting.value = true
    error.value = null
    try {
      // A queued placeholder isn't a real source yet — cancel its queue item.
      if (source.queued) {
        await knowledgeService.deleteQueueItem(-source.id)
      } else {
        await knowledgeService.deleteKnowledge(source.id)
      }
      if (selectedSourceId.value === source.id) {
        selectedSourceId.value = null
        selectedPageId.value = null
      }
      await Promise.all([fetchSources(), fetchQueue()])
    } catch (err: unknown) {
      console.error('Failed to delete source:', err)
      error.value = err instanceof Error ? err.message : 'Failed to delete source'
    } finally {
      isDeleting.value = false
    }
  }

  // ---- Link existing org-level knowledge to this agent (agent mode only) ----
  // Org sources are created with agent_id=NULL, so they never auto-link to an
  // agent; this picker restores the ability to attach them from the agent tab.
  const linkPickerOpen = ref(false)
  const orgSources = ref<KnowledgeItem[]>([])
  const isLoadingOrgSources = ref(false)
  const orgSourcesError = ref<string | null>(null)
  // Knowledge ids with a link/unlink request in flight (per-row busy state).
  const linkingIds = ref<Set<number>>(new Set())

  // Ids already linked to this agent — drives the Link/Unlink toggle per row.
  const linkedSourceIds = computed(() => new Set(sources.value.map((s) => s.id)))

  const loadOrgSources = async () => {
    isLoadingOrgSources.value = true
    orgSourcesError.value = null
    try {
      const response = await knowledgeService.getKnowledgeByOrganization(organizationId, 1, 100)
      orgSources.value = response.knowledge || []
    } catch (err) {
      console.error('Failed to load organization knowledge:', err)
      orgSourcesError.value = 'Failed to load your organization’s knowledge'
    } finally {
      isLoadingOrgSources.value = false
    }
  }

  const openLinkPicker = async () => {
    if (mode !== 'agent' || !agentId) return
    linkPickerOpen.value = true
    await loadOrgSources()
  }

  // Shared link/unlink runner: guards concurrent clicks per row, keeps the
  // busy-state Set in sync, refetches the agent's linked sources, and toasts.
  const runLinkOp = async (
    knowledgeId: number,
    op: (id: number, agentId: string) => Promise<unknown>,
    { successMsg, failMsg, onSuccess }: {
      successMsg: string
      failMsg: string
      onSuccess?: () => void
    },
  ) => {
    if (mode !== 'agent' || !agentId || linkingIds.value.has(knowledgeId)) return
    linkingIds.value.add(knowledgeId)
    try {
      await op(knowledgeId, agentId)
      onSuccess?.()
      await fetchSources()
      toast.success(successMsg)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : failMsg
      console.error(`${failMsg}:`, err)
      toast.error(failMsg, { description: msg })
    } finally {
      linkingIds.value.delete(knowledgeId)
    }
  }

  const linkSource = (knowledgeId: number) =>
    runLinkOp(knowledgeId, (id, aid) => knowledgeService.linkToAgent(id, aid), {
      successMsg: 'Knowledge linked to this agent',
      failMsg: 'Could not link knowledge',
    })

  const unlinkSource = (knowledgeId: number) =>
    runLinkOp(knowledgeId, (id, aid) => knowledgeService.unlinkFromAgent(id, aid), {
      successMsg: 'Knowledge removed from this agent',
      failMsg: 'Could not remove knowledge',
      // Clear the detail pane if the removed source was selected.
      onSuccess: () => {
        if (selectedSourceId.value === knowledgeId) {
          selectedSourceId.value = null
          selectedPageId.value = null
        }
      },
    })

  // ---- Link unlinked sources to an agent (org page) ----
  const isLinkingToAgent = ref(false)

  const linkSourcesToAgent = async (knowledgeIds: number[], targetAgentId: string, agentName: string) => {
    if (isLinkingToAgent.value || !knowledgeIds.length) return
    isLinkingToAgent.value = true
    try {
      const results = await Promise.allSettled(
        knowledgeIds.map((id) => knowledgeService.linkToAgent(id, targetAgentId)),
      )
      const failed = results.filter((r) => r.status === 'rejected').length
      if (failed) {
        toast.error('Some sources could not be linked', {
          description: `${failed} of ${knowledgeIds.length} did not link to ${agentName}. Try again.`,
        })
      } else {
        toast.success(`${agentName} now answers from ${knowledgeIds.length === 1 ? 'this source' : 'these sources'}`)
      }
    } finally {
      await fetchSources(true)
      isLinkingToAgent.value = false
    }
  }

  const agentLink = mode === 'agent' ? agentId : undefined

  // The plan's source cap refused the last add: the modal offers to replace an
  // existing source instead of a dead end. Holds the server's message.
  const sourceLimit = ref<string | null>(null)

  // Handle add/urls responses that report duplicates instead of throwing.
  const throwIfError = (res: { error?: string } | undefined) => {
    if (res?.error) throw new Error(res.error)
  }

  // Submit a new source from the add-source modal. Resolves true on success.
  // Crawl sources (website/sitemap/pdf) are queued and indexed in the
  // background; text is indexed immediately. Toasts announce the outcome.
  const submitSource = async (payload: AddSourcePayload): Promise<boolean> => {
    error.value = null
    sourceLimit.value = null
    const linkedAgentId = payload.agentId ?? agentLink
    try {
      if (payload.type === 'website') {
        throwIfError(
          await knowledgeService.addUrls(
            organizationId,
            [payload.url],
            linkedAgentId,
            undefined,
            // "This page only" is a one-page cap; the others are crawl scopes.
            payload.scope === 'page' ? 1 : undefined,
            payload.scope === 'page' ? undefined : payload.scope,
          ),
        )
        toast.success('Queued for crawling', {
          description: `${payload.url} — we’ll notify you when indexing is done.`,
        })
      } else if (payload.type === 'sitemap') {
        throwIfError(await knowledgeService.addSitemap(organizationId, payload.url, linkedAgentId))
        toast.success('Queued for crawling', {
          description: `${payload.url} — discovering pages from the sitemap.`,
        })
      } else if (payload.type === 'pdf') {
        await knowledgeService.uploadPdfFiles(payload.files, organizationId, linkedAgentId)
        toast.success('Queued for crawling', {
          description: 'Your document is being parsed and indexed.',
        })
      } else {
        await knowledgeService.addText(organizationId, payload.title, payload.content, linkedAgentId)
        toast.success('Page added', {
          description: `${payload.title} is now in your knowledge base.`,
        })
      }
      await Promise.all([fetchSources(), fetchQueue()])
      return true
    } catch (err: unknown) {
      // Surface add-source failures via toast only (the inline error banner is
      // reserved for the read/edit pane), so the user doesn't see it twice.
      const msg = err instanceof Error ? err.message : 'Failed to add source'
      console.error('Failed to add source:', err)
      if (isKnowledgeSourceLimit(msg)) {
        // The org's sources are the ones that count, whichever mode this is
        sourceLimit.value = msg
        await loadOrgSources()
        return false
      }
      // Plan caps get the offer toast when one applies; other failures the plain one
      void showPlanLimitError('Could not add source', msg)
      return false
    }
  }

  // Make room under the source cap: delete `replacedId` (and its pages), then add.
  const replaceSource = async (replacedId: number, payload: AddSourcePayload): Promise<boolean> => {
    try {
      await knowledgeService.deleteKnowledge(replacedId)
    } catch (err: unknown) {
      console.error('Failed to replace source:', err)
      toast.error('Could not replace source', {
        description: err instanceof Error ? err.message : undefined,
      })
      return false
    }
    if (selectedSourceId.value === replacedId) {
      selectedSourceId.value = null
      selectedPageId.value = null
    }
    const added = await submitSource(payload)
    // The old source is gone either way; a failed add must not leave it listed
    if (!added) await Promise.all([fetchSources(), fetchQueue()])
    return added
  }

  const refresh = async () => {
    await Promise.all([fetchSources(), fetchQueue()])
    // Baseline the queue snapshot so the first poll can detect a crawl that
    // finishes before it is ever observed as active.
    lastQueueIds = queueIds()
    crawlingNames = activeCrawlNames()
  }

  const startPolling = () => {
    if (pollTimer) return
    pollTimer = setInterval(async () => {
      await fetchQueue()
      const active = activeCrawlNames()
      const currentIds = queueIds()
      // Reconcile when a crawl is in flight OR the queue changed since the last
      // tick (an item was added or finished/removed) — the latter catches a
      // crawl that completed within a single poll window.
      if (active.size || setsDiffer(currentIds, lastQueueIds)) {
        await fetchSources(true)
        // Force-refresh the content of any expanded source that is (or just was)
        // crawling, so newly-extracted pages appear without a manual re-expand.
        const touched = new Set<string>([...active, ...crawlingNames])
        for (const source of sources.value) {
          if (source.expanded && touched.has(source.name)) {
            await loadSourceContent(source.id, true)
          }
        }
      }
      crawlingNames = active
      lastQueueIds = currentIds
    }, POLL_INTERVAL_MS)
  }

  const stopPolling = () => {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  return {
    // state
    sources,
    sourceTotal,
    queueItems,
    isLoading,
    error,
    query,
    selectedSourceId,
    selectedPageId,
    editing,
    isAddingPage,
    draftTitle,
    draftContent,
    draftUrl,
    isSaving,
    isDeleting,
    linkPickerOpen,
    orgSources,
    isLoadingOrgSources,
    orgSourcesError,
    linkingIds,
    isLinkingToAgent,
    sourceLimit,
    // computed
    selectedSource,
    selectedPage,
    filteredSources,
    linkedSourceIds,
    // helpers for the view
    sourceStatus,
    pagesSoFar,
    pageRows,
    // actions
    fetchSources,
    fetchQueue,
    refresh,
    toggleSource,
    selectPage,
    startEdit,
    startAddPage,
    cancelEdit,
    savePage,
    deletePage,
    deleteSource,
    submitSource,
    replaceSource,
    openLinkPicker,
    linkSource,
    unlinkSource,
    linkSourcesToAgent,
    startPolling,
    stopPolling,
  }
}
