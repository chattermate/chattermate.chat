import { test, expect, customizeAgent } from '@e2e'

// Screenshot baselines are generated on Linux in CI (the nightly job, or the e2e
// workflow run by hand with "update snapshots") and committed from its artifact.
// Never commit a baseline made on a Mac: fonts render differently.

// The widget wears the agent's theme, never the visitor's light/dark setting, so the
// dark shots come from a dark theme, saved with its colours as the dashboard's
// theme picker saves them (frontend/src/utils/chatThemes.ts).
const CALM_MINT = {
  chat_style: 'CALM_MINT',
  chat_background_color: '#0E1A1A',
  chat_text_color: '#DDF7F3',
  chat_bubble_color: '#5FE3D6',
  accent_color: '#5FE3D6',
  font_family: 'Instrument Sans, sans-serif',
}
const THEMES = { light: {}, dark: CALM_MINT }

test.describe('widget appearance', () => {
  for (const [scheme, theme] of Object.entries(THEMES)) {
    test(`launcher and open chat, ${scheme} @visual @widget`, async ({ agent, adminApi, widget }) => {
      // Fixed name and text, so nothing in the shot changes from run to run (the
      // avatar is drawn from the name, too).
      await adminApi.put(`/agent/${agent.id}`, { data: { display_name: 'Acme Support' } })
      await customizeAgent(adminApi, agent.id, { welcome_message: 'Hi! How can we help today?', ...theme })
      await widget.embed()
      await expect(widget.launcher).toBeVisible()
      await expect(widget.launcher).toHaveScreenshot(`launcher-${scheme}.png`)

      await widget.open()
      await expect(widget.welcomeMessage).toBeVisible()
      await expect(widget.agentName).toHaveText('Acme Support')
      await expect(widget.panel).toHaveScreenshot(`chat-${scheme}.png`)
    })
  }
})
