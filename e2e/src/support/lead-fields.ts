import { expect } from '@playwright/test'
import type { ApiClient } from '../api/client'
import { enableLeadCapture, type LeadField } from '../api/agents'
import { findPerson } from '../api/people'
import type { ChatWidget } from '../components/chat-widget'
import type { FakeLlm } from '../fakes/llm'
import type { TestAgent } from '../fixtures'
import { AI_REPLY } from './timeouts'

/** A detail beyond email/name/company/phone, as a business adds it on the Lead Capture tab. */
export const DEMO_TIME: LeadField = { key: 'preferred_demo_time', label: 'Preferred demo time' }

const ASK = 'Happy to set that up. What is your email, and when suits you for a demo?'
const RECORDED = 'Thanks! Someone from sales will reach out.'

/**
 * A visitor books a demo with an agent that also collects DEMO_TIME, and the agent
 * records the lead. Resolves with the prompt the agent saw when it recorded it.
 */
export async function bookDemoWithTime(
  agent: TestAgent, widget: ChatWidget, llm: FakeLlm, adminApi: ApiClient, demoTime: string,
): Promise<string> {
  await enableLeadCapture(adminApi, agent.id, [
    { key: 'email', standard: true, required: true },
    { key: 'name', standard: true },
    DEMO_TIME,
  ])
  const { email, name } = widget.customer
  await llm.script(agent, (s) => s
    .when(/@/).captureLead(RECORDED, { email, name, extra: { [DEMO_TIME.key]: demoTime } })
    .otherwise().reply(ASK))

  await widget.embed()
  await widget.open()
  await widget.send('I would like a demo')
  await expect(widget.lastAgentMessage()).toHaveText(ASK, AI_REPLY)
  await widget.send(`I am ${name}, ${email}. ${demoTime} works for me.`)
  await expect(widget.lastAgentMessage()).toHaveText(RECORDED, AI_REPLY)
  return (await llm.requests(agent)).at(-1)?.system ?? ''
}

/** What the lead's person record holds for a captured detail. */
export async function capturedDetail(adminApi: ApiClient, email: string, key: string): Promise<unknown> {
  return (await findPerson(adminApi, email)).captured_attributes?.[key]
}
