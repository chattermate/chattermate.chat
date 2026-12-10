import { test, expect, bookDemoWithTime, capturedDetail, currentAiConfig, DEMO_TIME, restoreAi, type AiConfig } from '@e2e'

// Groq replies through a `json` tool whose schema refuses any field it doesn't list;
// a custom lead field once made gpt-oss invent one and the reply failed (2026-12-08).
// Switches the org's AI provider, so it runs in the serial `org` project.

test.describe('lead capture on Groq', () => {
  let before: AiConfig

  test.beforeEach(async ({ adminApi }) => {
    before = await currentAiConfig(adminApi)
    // GROQ_BASE_URL (.env.e2e) points the groq SDK at the fake LLM
    await adminApi.post('/ai/setup', { data: { model_type: 'GROQ', model_name: 'openai/gpt-oss-120b', api_key: 'e2e-fake-key' } })
  })

  test.afterEach(async ({ adminApi }) => { await restoreAi(adminApi, before) })

  test('a detail the business added to the lead form is saved on the lead @leads', async ({ agent, widget, llm, adminApi }) => {
    await bookDemoWithTime(agent, widget, llm, adminApi, 'Friday morning')

    // Both replies went out through the json tool, and none was refused as Groq would
    const answers = (await llm.requests(agent)).map((t) => t.answeredWith)
    expect(answers.filter((a) => a === 'tool_call:json')).toHaveLength(2)
    expect(answers.filter((a) => a.startsWith('error:'))).toEqual([])
    await expect.poll(() => capturedDetail(adminApi, widget.customer.email, DEMO_TIME.key)).toBe('Friday morning')
  })
})
