import { test, expect, addKnowledgeWebsite, env, runWorkerOnce, unfinishedKnowledge, unique, KnowledgePage, KNOWLEDGE_INDEXED } from '@e2e'

// A customer's site whose CDN can't reach its server answers 522 with the CDN's
// own error page. That page was once learned as the site's content, so the
// agent told every visitor "the website is returning a connection error".
// The real crawler reads the pretend site here (scripts/stack.sh trusts it).

test('a website whose server is down is not learned, and the owner is told it is down @knowledge @workers', async ({ page, agent, adminApi, org }) => {
  const site = `${env.customerSiteUrl}/cdn-down/${unique('shop').toLowerCase()}`
  await addKnowledgeWebsite(adminApi, { orgId: org.orgId, agentId: agent.id, url: site })

  await runWorkerOnce('knowledge')
  // Tests run in parallel: another test's pass may be the one reading it.
  await expect.poll(() => unfinishedKnowledge(adminApi, agent.id), KNOWLEDGE_INDEXED).toEqual([
    { source: site, status: 'failed', error: expect.stringContaining('is down right now') },
  ])

  const knowledge = new KnowledgePage(page)
  await knowledge.gotoAgent(agent.id)
  await expect(knowledge.source(site)).toHaveCount(1)
  await expect(knowledge.sourceSummary(site)).toHaveText(/Failed/)
  await expect(knowledge.sourceError(site)).toContainText('is down right now')
  // Nothing from the CDN's error page became knowledge
  await expect(knowledge.noKnowledgeWarning).toBeVisible()
})
