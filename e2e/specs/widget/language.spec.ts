import { test, expect, customizeAgent, env } from '@e2e'

// The widget's language. A community install has English only: an agent whose
// saved look asks for another language (set through the API, or kept from a
// hosted account) still shows every label in English, left to right, and the
// customization screen has no language section. The languages themselves and
// their plan gating are covered by the hosted suite.

test.describe('widget language', () => {
  test('a saved language leaves a community widget in English @widget', async ({ agent, adminApi, widget, customizationPage, llm }) => {
    test.skip(env.edition !== 'oss', 'The hosted edition shows the widget in the saved language')
    await customizeAgent(adminApi, agent.id, { customization_metadata: { language: 'fr' } })
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))

    await widget.embed()
    await expect(widget.launcher).toHaveAccessibleName('Open chat')
    await widget.open()
    await expect(widget.chatPanel).toHaveAttribute('lang', 'en')
    await expect(widget.chatPanel).toHaveAttribute('dir', 'ltr')
    await expect(widget.sendButton).toBeVisible()
    await expect(widget.poweredBy).toBeVisible()
    await widget.send('Bonjour')
    await expect(widget.lastAgentMessage()).toHaveText('Happy to help!')

    await customizationPage.goto(agent.id)
    await expect(customizationPage.section('Language')).toHaveCount(0)
  })
})
