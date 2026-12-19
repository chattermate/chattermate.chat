import { test, expect, addKnowledgeText, unique, AI_REPLY } from '@e2e'

// Models often say "one moment, I'll check" in the same message as their knowledge
// search. That announcement is not the reply: the visitor gets the answer the model
// writes after the search, and never the announcement on its own.
const ANNOUNCEMENT = 'Einen Moment, ich schaue in unserer Wissensdatenbank nach.'
const ANSWER = 'Wir haben Montag bis Freitag von 9 bis 18 Uhr geöffnet.'

test.describe('knowledge answer after an announced search', () => {
  test.beforeEach(async ({ agent, adminApi, org }) => {
    await addKnowledgeText(adminApi, {
      orgId: org.orgId,
      agentId: agent.id,
      title: `Opening hours ${unique('HRS')}`,
      content: 'Opening hours: Monday to Friday, 9:00 to 18:00.',
    })
  })

  test('the answer written after the search reaches the visitor, not the announcement @knowledge', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s
      .when(/geöffnet/i).saying(ANNOUNCEMENT).callTool('search_knowledge_base', { query: 'Öffnungszeiten' })
      .thenReply(ANSWER))

    await widget.embed()
    await widget.open()
    await widget.send('Wann habt ihr geöffnet?')

    await expect(widget.lastAgentMessage()).toHaveText(ANSWER, AI_REPLY)
    await expect(widget.agentMessage(ANNOUNCEMENT)).toHaveCount(0)
  })

  test('a model that says nothing after its search is asked again and its answer is sent @knowledge', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s
      .when(/geöffnet/i).saying(ANNOUNCEMENT).callTool('search_knowledge_base', { query: 'Öffnungszeiten' })
      .thenSaysNothing(ANSWER))

    await widget.embed()
    await widget.open()
    await widget.send('Wann habt ihr geöffnet?')

    await expect(widget.lastAgentMessage()).toHaveText(ANSWER, AI_REPLY)
    await expect(widget.agentMessage(ANNOUNCEMENT)).toHaveCount(0)
    // The follow-up carried what the search found, with no tools to call
    const followUp = (await llm.requests(agent)).at(-1)
    expect(followUp?.tools).toEqual([])
    expect(followUp?.lastUser).toContain('Monday to Friday')
  })
})
