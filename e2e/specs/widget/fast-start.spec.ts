import { test, expect, customizeAgent, setAllowedDomains, AI_REPLY } from '@e2e'

// A first visitor's launcher shows in the dashboard's look as soon as the widget's
// frame page arrives, without waiting for the chat inside it to start (which on a
// slow network takes seconds). The frame page hands the loader the look itself.

const width = async (locator: { boundingBox(): Promise<{ width: number } | null> }) =>
  Math.round((await locator.boundingBox())?.width ?? 0)

// Well inside the loader's 8 s safety net, which would show a launcher anyway
const BEFORE_SAFETY_NET = { timeout: 4000 }

test.describe('widget fast start', () => {
  test('a first visitor sees the launcher in its look while the chat is still loading @widget', async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, {
      chat_bubble_color: '#6EA8FF',
      customization_metadata: { launcher: { size: 'sm', shape: 'circle', icon: 'chat' } },
    })

    await widget.embed({ chatHeldBack: true })

    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    await expect(widget.launcher).toHaveCSS('background-color', 'rgb(110, 168, 255)')
    await expect(widget.launcher).toHaveCSS('border-top-left-radius', '50%')
    await expect(widget.launcherIcon).toBeVisible()
    expect(await width(widget.launcher)).toBe(48)
  })

  test('a launcher the dashboard hides stays hidden while the chat is loading @widget', async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, { customization_metadata: { widget_display: { launcher: false } } })

    await widget.embed({ chatHeldBack: true, withTriggerButton: true })

    // Settled (not waiting for its look any more) and not drawn
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    await expect(widget.launcher).toBeHidden()
  })

  test('the site\'s own launcherStyle still wins while the chat is loading @widget', async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, { customization_metadata: { launcher: { size: 'lg' } } })

    await widget.embed({ chatHeldBack: true, config: { launcherStyle: { size: 'sm' } } })

    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    expect(await width(widget.launcher)).toBe(48)
  })

  test('once the chat catches up it starts as usual and keeps the look @widget', async ({ agent, adminApi, widget, llm }) => {
    await customizeAgent(adminApi, agent.id, { chat_bubble_color: '#10B981' })
    await llm.script(agent, (s) => s.otherwise().reply('Hello early bird.'))

    await widget.embed({ chatHeldBack: true })
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    await expect(widget.launcher).toHaveCSS('background-color', 'rgb(16, 185, 129)')

    await widget.letChatLoad()
    await widget.open()
    await widget.send('Hi')
    await expect(widget.lastAgentMessage()).toHaveText('Hello early bird.', AI_REPLY)
    await expect(widget.launcher).toHaveCSS('background-color', 'rgb(16, 185, 129)')
  })

  test('a site the widget\'s allowed domains refuse gets no look from it @widget @security', async ({ agent, adminApi, widget }) => {
    await customizeAgent(adminApi, agent.id, { chat_bubble_color: '#10B981' })
    await setAllowedDomains(adminApi, widget.widgetId, ['shop.example.com'])

    await widget.embed()
    await widget.launcher.click()
    await expect(widget.unavailableNotice).toBeVisible()
    await expect(widget.launcher).not.toHaveCSS('background-color', 'rgb(16, 185, 129)')
  })
})

test.describe('opening the chat before it has loaded', () => {
  test('the chat window opens at once with its outline, and becomes the chat when it loads @widget', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Ready now.'))
    await widget.embed({ chatHeldBack: true })
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)

    await widget.launcher.click()
    await expect(widget.loadingWindow).toBeVisible()
    await expect(widget.launcher).toHaveAttribute('aria-expanded', 'true')

    await widget.letChatLoad()
    await expect(widget.loadingWindow).toBeHidden()
    await widget.expectReady()
    await widget.send('Hi')
    await expect(widget.lastAgentMessage()).toHaveText('Ready now.', AI_REPLY)
  })

  test('the visitor\'s typing goes into the chat once it loads @widget', async ({ widget }) => {
    await widget.embed({ chatHeldBack: true })
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    await widget.launcher.click()

    await widget.letChatLoad()
    await widget.expectReady()
    await widget.waitForOpenMotion()
    await widget.page.keyboard.type('Hi there')
    await expect(widget.messageInput).toHaveValue('Hi there')
  })

  test('a visitor who moved on to the site\'s search box keeps typing there when the chat loads @widget', async ({ widget, isMobile }) => {
    test.skip(isMobile, 'On a phone the opening chat covers the whole page, search box included')
    await widget.embed({ chatHeldBack: true, withSearchBox: true })
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
    await widget.launcher.click()
    await expect(widget.loadingWindow).toBeVisible()

    await widget.hostSearchBox.click()
    await widget.page.keyboard.type('running')
    await widget.letChatLoad()
    await widget.expectReady()
    await widget.waitForOpenMotion()
    await widget.page.keyboard.type(' shoes')

    await expect(widget.hostSearchBox).toBeFocused()
    await expect(widget.hostSearchBox).toHaveValue('running shoes')
    await expect(widget.messageInput).toHaveValue('')
  })

  test('closing it early takes the outline away, and reopening brings it back @widget', async ({ widget }) => {
    await widget.embed({ chatHeldBack: true })
    await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)

    await widget.launcher.click()
    await expect(widget.loadingWindow).toBeVisible()
    // The outline's own close: on a phone the launcher is hidden while the chat is open
    await widget.loadingWindowClose.click()
    await expect(widget.loadingWindow).toBeHidden()
    await widget.launcher.click()
    await expect(widget.loadingWindow).toBeVisible()
  })

  test('the site\'s own trigger opens the outline at once with the launcher hidden @widget', async ({ widget }) => {
    await widget.embed({ chatHeldBack: true, withTriggerButton: true, config: { launcher: false } })
    await widget.hostChatButton.click()
    await expect(widget.loadingWindow).toBeVisible()
    await expect(widget.launcher).toBeHidden()
  })

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 390, height: 844 } })

    test('the full-screen outline can be closed while the chat loads @widget', async ({ widget }) => {
      await widget.embed({ chatHeldBack: true })
      await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)

      await widget.launcher.click()
      await expect(widget.loadingWindow).toBeVisible()
      await widget.loadingWindowClose.click()
      await expect(widget.loadingWindow).toBeHidden()
      await expect(widget.launcher).toHaveAttribute('aria-expanded', 'false')
      await expect(widget.launcher).toBeVisible()
    })
  })

  for (const displayMode of ['sidebar-right', 'search-bar'] as const) {
    test(`the outline also shows in the ${displayMode} layout @widget`, async ({ widget }) => {
      await widget.embed({ chatHeldBack: true, config: { displayMode } })
      await expect.poll(() => widget.launcherShown(), BEFORE_SAFETY_NET).toBe(true)
      await widget.launcher.click()
      await expect(widget.loadingWindow).toBeVisible()
    })
  }

  test('a start that fails replaces the outline with the notice, and opening again recovers @widget', async ({ agent, widget, llm }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Back again.'))
    const start = await widget.failNextStart()
    await widget.embed()

    await widget.launcher.click()
    await expect(widget.loadingWindow).toBeVisible()
    await start.fail()
    await expect(widget.unavailableNotice).toBeVisible()
    await expect(widget.loadingWindow).toBeHidden()

    // Opening again retries
    await widget.api('close')
    await widget.open()
    await widget.send('Hi')
    await expect(widget.lastAgentMessage()).toHaveText('Back again.', AI_REPLY)
  })
})
