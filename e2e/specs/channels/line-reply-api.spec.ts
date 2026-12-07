import { test, expect, channels, env, expectUnchanged, unique, AI_REPLY, HANDOVER_NOTICE } from '@e2e'

// LINE counts push messages toward the Official Account's monthly quota but not
// replies made with a message's reply token. A token answers once, within about a
// minute, so the quick AI answer goes as a reply and anything later as a push.
// Tokens are kept in Redis, so those tests are @redis (the nightly prod-like run);
// without Redis every message is pushed.
test.describe('LINE replies', () => {
  test('the AI\'s quick answer goes out free through the Reply API, once per message @channels @redis', async ({ agent, llm, adminApi, request }) => {
    await llm.script(agent, (s) => s
      .when(/opening hours/i).reply('We are open 9am to 5pm, Monday to Friday.')
      .when(/weekend/i).reply('We are closed at weekends.')
      .otherwise().reply('Happy to help!'))

    const chat = (await channels.LINE({ api: adminApi, request, agentId: agent.id })).chatWith(unique('Mei'))
    await chat.send('What are your opening hours?')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['We are open 9am to 5pm, Monday to Friday.'])

    // The next message brings its own token
    await chat.send('And at the weekend?')
    await expect.poll(() => chat.replies(), AI_REPLY).toEqual([
      'We are open 9am to 5pm, Monday to Friday.',
      'We are closed at weekends.',
    ])
    expect(await chat.deliveries()).toEqual(['reply', 'reply'])
    await expectUnchanged('LINE replies', () => chat.replies())
  })

  test('a reply token LINE refuses still gets the answer to the customer, by push @channels @redis', async ({ agent, llm, adminApi, request }) => {
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))

    const chat = (await channels.LINE({ api: adminApi, request, agentId: agent.id })).chatWith(unique('Ken'))
    await chat.refusesNextReplyToken()
    await chat.send('Hello?')

    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Happy to help!'])
    expect(await chat.deliveries()).toEqual(['push'])
    await expectUnchanged('LINE replies', () => chat.replies())
  })

  test('without Redis to keep tokens in, answers still arrive, by push @channels', async ({ agent, llm, adminApi, request }) => {
    test.skip(env.redis, 'The stack keeps reply tokens in Redis')
    await llm.script(agent, (s) => s.otherwise().reply('Happy to help!'))

    const chat = (await channels.LINE({ api: adminApi, request, agentId: agent.id })).chatWith(unique('Yui'))
    await chat.send('Hello?')

    await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Happy to help!'])
    expect(await chat.deliveries()).toEqual(['push'])
  })

  test.describe('after a handover', () => {
    test.use({ agentSettings: { transferToHuman: true } })

    test('the teammate\'s messages go by push once the token is used @channels @handover @redis', async ({ agent, llm, adminApi, request, inbox }) => {
      await llm.script(agent, (s) => s
        .when(/human|person/i).handOver('Let me connect you with a teammate.')
        .otherwise().reply('Happy to help!'))

      const customer = unique('Aiko')
      const chat = (await channels.LINE({ api: adminApi, request, agentId: agent.id })).chatWith(customer, { profileName: customer })
      await chat.send('I want to talk to a person')
      await expect.poll(() => chat.replies(), AI_REPLY).toEqual(['Let me connect you with a teammate.'])

      await inbox.goto()
      await inbox.openConversationWith(customer)
      await inbox.takeOver()
      await inbox.reply('Hi, this is Sam. How can I help?')

      await expect.poll(() => chat.replies(), AI_REPLY).toEqual([
        'Let me connect you with a teammate.',
        HANDOVER_NOTICE,
        'Hi, this is Sam. How can I help?',
      ])
      expect(await chat.deliveries()).toEqual(['reply', 'push', 'push'])
    })
  })
})
