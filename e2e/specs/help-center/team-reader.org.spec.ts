import {
  test, expect, AI_REPLY, createArticle, customizeAgent, enableHelpCenter, FaqPage, helpCenterChat, HelpCenterReaderPage,
  LoginPage, setArticleStatus, setHelpCenterChat, Sidebar, turnOnAskAi, unique, unpublishHelpCenter, type HelpCenterChat,
} from '@e2e'

// The help center inside the dashboard: every teammate reads it from the sidebar,
// published or not, so a help center can be kept for the team alone. The widget
// offers it to customers only while it is public and the agent's switch is on.
// Publishing and Ask AI are org-wide, so this runs in the serial `org` project.

let before: HelpCenterChat

test.beforeEach(async ({ adminApi }) => { before = await helpCenterChat(adminApi) })

test.afterEach(async ({ adminApi }) => { await setHelpCenterChat(adminApi, before) })

test('a teammate who cannot edit articles reads them and asks the AI in the dashboard, while the help center is not public @help-center', async ({ adminApi, agent, llm, makeMember, anonymousPage, page }) => {
  await unpublishHelpCenter(adminApi)
  await turnOnAskAi(adminApi, agent.id)
  const code = unique('HC')
  const question = `How do I reset my router ${code}?`
  const published = await createArticle(adminApi, { question, answer: `Hold the reset button for ten seconds. Reference ${code}.` })
  await setArticleStatus(adminApi, published.id, 'published')
  await createArticle(adminApi, { question: `A draft about routers ${code}`, answer: 'Not ready yet.' })
  await llm.script(agent, (s) => s.otherwise().reply('Hold the reset button for ten seconds.'))

  // An Agent-role teammate: no knowledge permissions
  const member = await makeMember()
  const login = new LoginPage(anonymousPage)
  await login.goto()
  await login.signIn(member.email, member.password)
  await expect(anonymousPage).not.toHaveURL(/\/login/)
  await new Sidebar(anonymousPage).link('Help center').click()

  const reader = new HelpCenterReaderPage(anonymousPage)
  await expect(reader.heading).toBeVisible()
  await reader.search(code)
  // Published articles only, and nothing to edit or open publicly
  await expect(reader.articles).toHaveCount(1)
  await expect(reader.article(question)).toBeVisible()
  await expect(reader.editArticles).toHaveCount(0)
  await expect(reader.customize).toHaveCount(0)
  await expect(reader.publicSite).toHaveCount(0)

  await reader.open(question)
  await expect(reader.articleBody).toContainText('Hold the reset button for ten seconds.')
  await expect(anonymousPage).toHaveURL(new RegExp(`/help-center/a/${published.slug}$`))

  await reader.backToArticles()
  // Ask AI runs its own prompt without the agent's script marker, so the fake LLM
  // finds this agent's script by its unique name in the question.
  await reader.ask(`How do I reset the ${agent.name} router?`)
  await expect(reader.answer).toHaveText('Hold the reset button for ten seconds.', AI_REPLY)

  // The admin gets the way to the editor and its customization from the same page
  const adminReader = new HelpCenterReaderPage(page)
  const editor = new FaqPage(page)
  await adminReader.goto()
  await adminReader.customize.click()
  await expect(editor.customizationTab).toHaveAttribute('aria-selected', 'true')
  await adminReader.goto()
  await adminReader.editArticles.click()
  await expect(editor.notPublicYet).toBeVisible()
})

test('the widget offers the help center only while it is public and the agent shows it @help-center @widget', async ({ adminApi, agent, widget, customizationPage }) => {
  await enableHelpCenter(adminApi)
  await customizeAgent(adminApi, agent.id, { quick_actions: ['Track my order'] })

  await widget.embed()
  await widget.open()
  await expect(widget.helpCenterLink).toBeVisible()

  // Chat customization: the preview follows the switch, and saving takes it off the widget
  await customizationPage.goto(agent.id)
  await customizationPage.setBehaviourSwitch('Show help center link', false)
  await expect(customizationPage.panelPreview.getByRole('link', { name: 'Browse the help center' })).toHaveCount(0)
  await customizationPage.setBehaviourSwitch('Show help center link', true)
  await expect(customizationPage.panelPreview.getByRole('link', { name: 'Browse the help center' })).toBeVisible()
  await customizationPage.setBehaviourSwitch('Show help center link', false)
  await customizationPage.save()

  await widget.embed()
  await widget.open()
  await expect(widget.suggestions.rows).toHaveText(['Track my order'])
  await expect(widget.helpCenterLink).toHaveCount(0)

  // Switched back on, but the help center is no longer public: still nothing to offer
  await customizeAgent(adminApi, agent.id, { quick_actions: ['Track my order'], show_help_center_link: true })
  await unpublishHelpCenter(adminApi)
  await widget.embed()
  await widget.open()
  await expect(widget.suggestions.rows).toHaveText(['Track my order'])
  await expect(widget.helpCenterLink).toHaveCount(0)
})
