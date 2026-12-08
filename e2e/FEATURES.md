# Feature coverage (OSS)

One row per user journey. Every feature PR adds or updates its row and the spec that covers it.

- **Priority:** P1 is the first waves, P2 comes later, N runs nightly only.
- **Status:** ✅ covered · 🚧 in progress · ⬜ not yet

| Feature | Journey | Spec | Pri | Status |
|---|---|---|---|---|
| Setup and auth | First-run setup creates the org and lands on the dashboard | `specs/setup/org.setup.ts` | P1 | ✅ |
| Setup and auth | Admin signs in | `specs/auth/login.spec.ts` | P1 | ✅ |
| Setup and auth | Wrong password shows an error | `specs/auth/login.spec.ts` | P1 | ✅ |
| Setup and auth | Sign out | `specs/auth/login.spec.ts` | P1 | ✅ |
| Dashboard shell | Each page names itself in the tab and the header breadcrumb; app icons are cache-busted | `specs/shell/shell.spec.ts` | P2 | ✅ |
| Dashboard shell | Settings fold into a group that opens on its own pages and remembers its state; the inbox rail keeps named icons | `specs/shell/shell.spec.ts` | P2 | ✅ |
| Dashboard shell | Theme switch, online/offline from the header and the account menu, Inbox badge after a handover; back on the dashboard a teammate set offline while away is Online again, but their own Offline sticks across reloads until they go Online | `specs/shell/shell.spec.ts` | P2 | ✅ |
| Dashboard shell | Notifications off on this device: landing banner (header pages) or inbox strip, drawer line and bell dot for never asked, blocked, iPhone Safari and failed registration; Turn on / Try again clears them; Not now holds the banner back 7 days, the inbox strip stays; Show me how gives per-browser unblock steps | `specs/shell/push-off.spec.ts` | P2 | ✅ |
| Inbox | A handed-over chat waits in Waiting for a human with the AI's reason and summary; taking it over pauses the AI and moves it to Your inbox | `specs/inbox/inbox.spec.ts` | P1 | ✅ |
| Inbox | Hand back to AI: the customer is told and the AI answers the next message; the chat moves through the views (yours, AI handling, waiting again via Hand to my team) | `specs/inbox/inbox.spec.ts` | P1 | ✅ |
| Inbox | A chat open in the inbox that nobody holds (the AI answering, or waiting) shows the customer's messages and the AI's answers as they come, and its row with them | `specs/inbox/inbox.spec.ts` | P1 | ✅ |
| Inbox | Below 1440px the details open over the thread and Escape closes them; search finds a customer by name or email, and a chat by what the customer or the AI said in it | `specs/inbox/inbox.spec.ts` | P2 | ✅ |
| Inbox | A note on a waiting chat needs no takeover and never reaches the customer's widget | `specs/inbox/notes.spec.ts` | P1 | ✅ |
| Inbox | An @-mention notifies the teammate and lists the chat in their Mentions view | `specs/inbox/notes.spec.ts` | P2 | ✅ |
| Inbox | The customer's reply in a chat you hold, and a closed chat they reopen, show in your notifications; with Let AI answer off a new chat pages the team as waiting, and a reopened one as reopened | `specs/inbox/message-notifications.spec.ts` | P1 | ✅ |
| Inbox | Assigning a chat gives it to the teammate and takes it out of your inbox; one taken from you leaves your inbox live, without a reload | `specs/inbox/handling.spec.ts` | P1 | ✅ |
| Inbox | Close asks first, tells the customer and files the chat under Closed; Send and close sends the reply, then closes once confirmed | `specs/inbox/handling.spec.ts` | P1 | ✅ |
| Inbox | A half-written note never becomes the reply when the chat is taken over | `specs/inbox/handling.spec.ts` | P1 | ✅ |
| Inbox | The reply box grows with a long pasted reply up to half the pane; dragging its top edge makes it taller and the height is remembered; the reply still sends; on a phone it only grows (no handle); on a touch keyboard Enter starts a new line and the lines reach the widget | `specs/inbox/composer.spec.ts` | P2 | ✅ |
| Inbox | J/K move through the list, / finds, ? shows the shortcuts, E then Enter closes a chat you hold and moves on to the next (E on one you don't says why); a closed chat reopens as yours; on a phone the list and thread take turns | `specs/inbox/handling.spec.ts` | P2 | ✅ |
| Inbox | Edit a reply you sent (15 minutes): the widget and Telegram show the new text marked Edited; WhatsApp and the other channels that can't change a sent message offer no Edit | `specs/inbox/handling.spec.ts`, `specs/channels/edits.spec.ts` | P1 | ✅ |
| Setup and auth | Agent role is denied AI settings | `specs/auth/login.spec.ts` | P1 | ✅ |
| Setup and auth | Sign-out, deactivation and a password change end sessions server-side; a refresh token is not an access token | `specs/auth/sessions.spec.ts` | P1 | ✅ |
| Setup and auth | Single sign-on: a member signs in with Google Workspace, a Microsoft work account on a verified domain, or a personal Microsoft account; again on another device, and after the Google address changes | `specs/auth/sso.spec.ts` | P1 | ✅ |
| Setup and auth | Single sign-on refusals: an unknown address is told to ask for an invite; an account the provider can't vouch for isn't linked and the password still works; cancelling at the provider; a deep link survives the round trip; the return link can't be replayed in another browser | `specs/auth/sso.spec.ts` | P1 | ✅ |
| Team | The Agent role is refused every admin API; sees channels without secrets; assigned-only sees just its group's handovers | `specs/team/permissions.spec.ts` | P1 | ✅ |
| In-app actions | The agent runs a site action and answers from its result; two actions in a row; a failing action is reported; arguments that break the schema never reach the site | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | Always-ask shows what the site says it will do and waits for the visitor (no stops it, yes runs it once); an overwrite shows current vs new | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | An action's own confirm text shows its links on the card (new tab, noopener), and approving still runs it once | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | Confirm text takes its links from the page context (a missing one shows its words only), and a card shown again after a reload keeps them | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | A dropped connection mid-action still runs it exactly once | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | No actions on a widget not limited to the site, or once turned off | `specs/actions/in-app-actions.spec.ts` | P1 | ✅ |
| In-app actions | Ask anything agents keep the palette: an always-ask action's card shows and a yes runs it once; a site message keeps its chip; a guide's card, steps, action reply and receipt | `specs/actions/ask-anything.spec.ts` | P1 | ✅ |
| In-app actions | A site message is answered with a chip; page context reaches the agent as data; a pasted password is held back | `specs/actions/site-messages.spec.ts` | P1 | ✅ |
| In-app actions | An app event with data gets the agent's reply (data fenced, no visitor message); events sent together get one reply and still move the journey; an event without reply never calls the model; tapping send while its reply still types out sends the visitor's message | `specs/actions/app-events.spec.ts` | P1 | ✅ |
| In-app actions | Actions tab: the form refuses a bad name or JSON, saves, turns an action off and deletes it | `specs/actions/actions-tab.spec.ts` | P1 | ✅ |
| In-app actions | Actions tab: a name already taken is refused by the server and the form stays open | `specs/actions/actions-tab.spec.ts` | P1 | ✅ |
| In-app actions | Actions tab: an asking action saves its confirm text; an unsafe link in it is refused by the server | `specs/actions/actions-tab.spec.ts` | P1 | ✅ |
| In-app actions | Actions tab: switches and delete buttons stay in view beside the open form; the tab fits a phone | `specs/actions/actions-tab.spec.ts` | P2 | ✅ |
| Journeys | A journey opens by itself with its plan, moves on app events and a tapped reply (shown as the visitor's answer, with a line saying what the action did), then finishes, without calling the model; keeping a value leaves the step and offers the reply again | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | A reply to a step reaches the agent with the step's message, stored once; the step stays until done | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | The agent is told which actions finish the user's step, and still has every other action | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | After sending, the list follows down to the typing bubble; the pinned guide adds no sideways scroll | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | A step that moves on during a reply waits for it; a later message (a human agent's) goes below the step's message, never above | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | The visitor skips a step, or hides the guide for good | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | The funnel shows how far visitors got, per step, who is stuck on a step, and opens that step | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | A step's replies stay after a plain answer and after a failed action, and its message shows once | `specs/journeys/journeys.spec.ts` | P1 | ✅ |
| Journeys | Build from a template: sample-context preview, "Action succeeds" picks a declared action, an action chip allows it, save, put live | `specs/journeys/journey-editor.spec.ts` | P1 | ✅ |
| Journeys | Leaving the editor with unsaved changes asks first; Keep editing / Leave | `specs/journeys/journey-editor.spec.ts` | P1 | ✅ |
| Journeys | The editor blocks a step with no title; a key already taken is refused and stays unsaved | `specs/journeys/journey-editor.spec.ts` | P1 | ✅ |
| Journeys | The tab lines up with the agent header; the editor fits a phone | `specs/journeys/journey-editor.spec.ts` | P2 | ✅ |
| People | A user the site's app signed in, who only followed a journey, is on the Signed in tab (not the lead directory) with the journey's progress | `specs/leads/signed-in-people.spec.ts` | P1 | ✅ |
| Widget chat | Customer gets the AI answer | `specs/widget/widget-chat.spec.ts` | P1 | ✅ |
| Widget chat | History survives a reload | `specs/widget/widget-chat.spec.ts` | P1 | ✅ |
| Widget chat | The dashboard's iframe snippet chats (its socket comes from the API's own origin) | `specs/widget/iframe-snippet.spec.ts` | P1 | ✅ |
| Widget install | Enterprise: the Widget tab's "Copy prompt for my AI builder" carries this widget's snippet; "What gets copied" stays closed until asked for. Open source: no prompt | `specs/widget/ai-install-prompt.spec.ts` | P2 | ✅ |
| Widget chat | First authorization answer lost (socket gets the anonymous token) → widget authorizes again and chats | `specs/widget/widget-chat.spec.ts` | P1 | ✅ |
| Widget chat | A visitor whose token runs out (`@slow`) or is revoked (`@redis`) while the page is open gets the chat back when the connection drops: the refused reconnect authorizes again, once, for a live token instead of retrying the dead one | `specs/widget/token-lapse.spec.ts` | P1 | ✅ |
| Widget chat | Email-first agent (gate → chat, person recorded), Ask anything panel, lead capture with no email asked — each also with the first authorization lost | `specs/widget/chat-styles.spec.ts` | P1 | ✅ |
| Widget chat | Agent wraps up → customer rates the chat → rating stored against the agent | `specs/widget/rating.spec.ts` | P1 | ✅ |
| Widget chat | Reply buttons on: AI offers buttons, a tap answers and they go at once; off: no buttons | `specs/widget/reply-buttons.spec.ts` | P2 | ✅ |
| Widget chat | A second browser that types a customer's email gets its own empty conversation (the owner keeps theirs), can't rename them or make them a lead, and an address claimed before its owner signs in yields none of their chats | `specs/widget/conversation-ownership.spec.ts` | P1 | ✅ |
| Widget chat | Scoping keeps a visitor's own conversation: a second tab joins it; a visitor the site signed in finds it in another browser, and after `ChatterMate.identify()` | `specs/widget/conversation-ownership.spec.ts` | P1 | ✅ |
| Widget chat | Provider error, provider timeout and malformed reply each end in an apology; the next message works | `specs/widget/ai-failures.spec.ts` | P1 | ✅ |
| Human handover | AI hands over → contact form → agent takes over → two-way messages → the AI stays silent | `specs/handover/handover.spec.ts` | P1 | ✅ |
| Human handover | Hand to my team asks the visitor for the name and email we lack, and the team sees them | `specs/handover/hand-to-team.spec.ts` | P1 | ✅ |
| Human handover | After hours, or nobody online: the chat waits in the team's queue with a reply that says so | `specs/handover/after-hours.org.spec.ts`, `nobody-online.spec.ts` | P1 | ✅ |
| Human handover | A visitor's attachment reaches the teammate through a signed link | `specs/handover/attachments.spec.ts` | P2 | ✅ |
| Human handover | An open dashboard keeps its teammate available; one closed without signing out stops getting handovers until they come back | `specs/handover/left-without-signing-out.spec.ts` | P1 | ✅ |
| Human handover | A teammate on their phone keeps getting handovers after it locks; push to a laptop browser alone does not | `specs/handover/phone-teammate.spec.ts` | P1 | ✅ |
| Agents | Create in the dashboard → edit instructions → they reach the model | `specs/agents/agent-editor.spec.ts` | P1 | ✅ |
| Agents | Duplicate from the card menu makes a "(copy)" with the same instructions; Delete says what goes with it (widget stops working) and what stays, removes the card, and the agent's past chat stays in the inbox | `specs/agents/duplicate-delete.spec.ts` | P2 | ✅ |
| Agents | Every agent gets the new panel: one that chose the original widget and a new one, in the preview and on the site; no design choice left | `specs/agents/widget-design.spec.ts` | P1 | ✅ |
| Agents | Set Offline from the agent header: an open website chat's header says Offline without a reload, the chat stops getting AI replies, gets the offline message once (no feedback buttons on it), is asked for an email unless the agent's "Ask for their email" is off, and waits in the inbox, and the AI answers again once back Online; on a channel the customer gets the offline message once and no AI reply; the agent's own offline message (written in its settings) is sent instead of the default | `specs/agents/online-offline.spec.ts` | P1 | ✅ |
| Agents | Toggles (handover, rating, reply buttons) | — | P1 | ⬜ |
| Knowledge | Add text → answer is grounded in it (real search) | `specs/knowledge/knowledge-answer.spec.ts` | P1 | ✅ |
| Knowledge | Deleted knowledge stops reaching the model; one agent's never reaches another's | `specs/knowledge/knowledge-lifecycle.spec.ts` | P1 | ✅ |
| Knowledge | An uploaded PDF is indexed by the knowledge worker and answered from | `specs/knowledge/knowledge-pdf.spec.ts` | P2 | ✅ |
| Knowledge | A website still being read is listed once, marked as crawling, and answered from its first pages | `specs/knowledge/knowledge-learning.spec.ts` | P1 | ✅ |
| Knowledge | A website whose server is down (CDN 522) is crawled for real, fails with "is down right now" on the source, and none of the CDN's error page becomes knowledge | `specs/knowledge/knowledge-site-down.spec.ts` | P1 | ✅ |
| Knowledge | An agent with no knowledge warns and links an org source from the warning; removing an agent's last source warns it will have none left; the Knowledge page asks which agent a source is for, and tags one added for none | `specs/knowledge/knowledge-agent-linking.spec.ts` | P1 | ✅ |
| AI config | Rejected key is reported (exact message) and agents keep working; the saved key is the one used | `specs/settings/ai-config.org.spec.ts` | P1 | ✅ |
| Tickets | AI opens a ticket → listed → agent changes status | `specs/tickets/ai-ticket.spec.ts` | P1 | ✅ |
| Tickets | Resolving tells the customer in their chat | `specs/tickets/ai-ticket.spec.ts` | P1 | ✅ |
| Tickets | Confirmation window runs out → closed → customer rates → CSAT kept, and the ask is in the thread (worker, `@redis`) | `specs/tickets/ai-ticket.spec.ts` | P2 | ✅ |
| Lead capture | Visitor shares details → appears as a Lead in People with their name and company | `specs/leads/lead-capture.spec.ts` | P1 | ✅ |
| People | Rename, phone, mark customer; international and unique phones; a WhatsApp contact keeps their number | `specs/leads/people.spec.ts` | P2 | ✅ |
| Team | Admin adds an agent who signs in to the inbox; Agent role sees only Inbox/People/Settings | `specs/team/team.spec.ts` | P1 | ✅ |
| Team | Groups management UI | — | P1 | ⬜ |
| Widget JS API | open/close/isOpen; hidden launcher + page's own trigger button; `logout()` starts a fresh anonymous visitor (the signed-in conversation is closed, not shown); Escape inside the frame closes a sidebar drawer; a token-auth visitor whose 60s token lapsed is re-identified by the site's `tokenProvider` and keeps the conversation (`@slow`) | `specs/widget/js-api.spec.ts` | P1 | ✅ |
| Widget placement | Left side; sidebar mode; dashboard display settings with no code, site config wins; welcome message and colour | `specs/widget/placement.spec.ts` | P1 | ✅ |
| Widget allowed domains | No list: works on any site incl. localhost (no CORS for the site); a list blocks other sites with a notice and allows its own; clearing it reopens | `specs/widget/allowed-domains.spec.ts` | P1 | ✅ |
| Go live | The install code is a click from the agent header ("Go live on your site", hidden on the Go live tab) and from Chat Customization's "Get the install code" | `specs/agents/go-live.spec.ts` | P2 | ✅ |
| Widget allowed domains | Dashboard editor (Agent → Widget tab): a pasted URL saves as its host; `*.com`, `*.co.uk`, a bad port and a bare name are explained and not saved; the 21st domain says "At most 20 domains"; the list takes effect on the customer site (refused, then allowed), and removing every entry shows the any-site state; beside each embed code, the Content-Security-Policy sources a strict site must add (script-src for the loader, frame-src for the API and frame host; the iframe snippet needs no script-src) | `specs/settings/widget-allowed-domains.spec.ts` | P1 | ✅ |
| Widget frame | Server error on start → "Chat is unavailable right now", opening again retries and chats; a refused visitor (token required) or a refused site (allowed domains) is not retried | `specs/widget/frame-recovery.spec.ts` | P1 | ✅ |
| Widget frame | A site with a strict Content-Security-Policy: one that lets our frame in gets the framed chat; one that allows no frames still chats, built inside the page by the in-page fallback (the frozen last-release loader), and keeps the conversation across a reload; on a site our CORS doesn't list, the in-page chat shows its can't-load card rather than nothing | `specs/widget/strict-csp.spec.ts` | P1 | ✅ |
| Widget frame | The last release's cached loader (v1.0.27, served as `/webclient/chattermate-legacy.min.js`: srcdoc + cross-origin /data, on the CORS-listed legacy origin 127.0.0.1:13001) still chats, keeps history across a reload, and is held to the widget's allowed domains (the server checks its origin) | `specs/widget/legacy-loader.spec.ts` | P1 | ✅ |
| Widget launcher | A new agent gets the medium launcher; size, shape, icon and animation chosen in the dashboard (preview at real size) show on the site, still under reduced motion; a transparent logo floats with no button and gets one while open; an opaque logo can't drop its background; a refused file (type, too small) saves nothing; removing the logo brings back the dots; a returning visitor's launcher shows in its saved look before the chat has loaded; the site's own `launcherStyle` wins; the launcher opens from the keyboard and reports `aria-expanded` | `specs/widget/launcher.spec.ts` | P1 | ✅ |
| Widget window size | A preset chosen in Widget placement sizes the chat window on the site | `specs/widget/launcher.spec.ts` | P1 | ✅ |
| Widget fast start | A first visitor's launcher shows in the dashboard's colour, size, shape and icon while the widget's bundle is still held back (the frame page hands the look over); a launcher the dashboard hides stays hidden and the site's own `launcherStyle` still wins meanwhile; the chat then starts as usual; a site the allowed domains refuse gets no look | `specs/widget/fast-start.spec.ts` | P1 | ✅ |
| Widget fast start | Opening the chat before it has loaded shows the window's outline at once ("Loading chat…"), which becomes the chat when it loads and the visitor can chat; the visitor's typing goes into the chat once it loads, but a visitor who moved on to the site's own search box meanwhile keeps focus and typing there; closing early hides it and reopening brings it back; on a phone the full-screen outline has its own close button; the site's own trigger with the launcher hidden, the sidebar and search-bar layouts get it too; a start that fails replaces it with the unavailable notice and opening again recovers | `specs/widget/fast-start.spec.ts` | P1 | ✅ |
| Widget placement | `open({message})`, events | — | P1 | ⬜ |
| Token-auth widget | Server-issued token → chat works; no, tampered, other-widget or expired token is refused | `specs/widget/token-auth.spec.ts` | P1 | ✅ |
| Reply buttons | Telegram, WhatsApp, Messenger, Instagram: AI offers buttons, a tap gets the next answer | `specs/channels/reply-buttons.spec.ts` | P2 | ✅ |
| Reply buttons | Widget quick replies; typed-number matching | — | P2 | ⬜ |
| Help center | Only published articles are public; unpublishing takes one down | `specs/help-center/publishing.org.spec.ts` | P2 | ✅ |
| Help center | Unpublished, the dashboard says "Not public yet" and offers Publish instead of a link to a missing page; publishing puts the site live and links to it | `specs/help-center/publish-from-dashboard.org.spec.ts` | P2 | ✅ |
| Help center | The agent's chat widget shows and chats on the help center even when its allowed domains list other sites | `specs/help-center/chat-widget.org.spec.ts` | P2 | ✅ |
| Help center | Search | — | P2 | ⬜ |
| Workflows | One-message flow greets once and answers once with no AI call; a question branches on the answer; AND across two answers (true, false, an answer that looks like code, a non-number); a missing branch stops instead of taking the other; a handover node says its own line with no AI call, shows the handover card live, asks for contact details and reaches the team; a team picked on the handover node in the builder gets the chat instead of the agent's default team; a node whose team was deleted hands over to the agent's own team | `specs/workflows/workflows.spec.ts` | P2 | ✅ |
| MCP connectors | An agent answers from a real MCP server's tool; header secrets masked on read, kept on save; a server that is down costs only its own tools, and Test says it could not connect | `specs/mcp/connectors.spec.ts` | P2 | ✅ |
| Channels | Telegram, WhatsApp, Messenger, Instagram, Slack, LINE, SMS (Twilio, Plivo), email: a signed inbound message gets the AI reply on the same channel | `specs/channels/replies.spec.ts` | P2 | ✅ |
| Channels | Email replies and account emails still arrive, once, when the main mail relay refuses every message: the fallback relay sends them | `specs/channels/email.spec.ts` | P1 | ✅ |
| Channels | Slack with "Thread each direct message" on: each top-level DM is its own conversation answered in its thread (with a reply-here hint), thread replies continue it, and its ticket updates land in that thread | `specs/channels/slack-dm-threads.spec.ts` | P2 | ✅ |
| Channels | Slack channel threads: once mentioned in a thread the bot reads what came before, answers the person who asked without @, keeps colleagues' replies (inbox "From …", told to the AI) without answering, ignores threads it was never in; a workspace on the old permissions shows as needing reconnect and is still answered | `specs/channels/slack-thread-follow.spec.ts` | P2 | ✅ |
| Channels | WhatsApp customer asks for a person → agent takes over in the inbox → reply goes out on WhatsApp; the teammate-joined message written on the Agent tab in the agent's own words, or switched off there; none when the agent has no Transfer to Human | `specs/channels/handover.spec.ts` | P2 | ✅ |
| Channels | Several WhatsApp numbers: Manage lists each with its agent; manage or disconnect one alone; Add number opens a blank form; an expired one leads to Reconnect | `specs/channels/whatsapp-numbers.spec.ts`, `specs/channels/needs-reconnect.spec.ts` | P2 | ✅ |
| Channels | Email reply is threaded (Re: subject, In-Reply-To) | `specs/channels/email.spec.ts` | P2 | ✅ |
| Channels | Each email subject is its own conversation titled with it; a reply (Re:) stays in its thread, In-Reply-To the customer's latest email and References back to the root; a teammate's reply after takeover lands in the same thread; replies carry the business's name when the inbox has none | `specs/channels/email.spec.ts` | P2 | ✅ |
| Channels | Email inbox setup: a new inbox shows its inbound webhook URL and where replies come from; the test email coming back in turns it to Receiving email, unanswered; an earlier test arriving late proves nothing; a sixth test in an hour is refused | `specs/channels/email-inbox.spec.ts` | P2 | ✅ |
| Channels | Email inboxes: Manage lists every inbox and Add inbox connects another; managing one keeps its address (read-only); disconnecting one leaves the others | `specs/channels/email-inboxes.spec.ts` | P2 | ✅ |
| Channels | Forged webhooks refused on every channel; echoes, receipts and bot messages never reach the model | `specs/channels/forged-webhooks.spec.ts` | P2 | ✅ |
| Channels | A refused send is marked Not delivered; list and long-title buttons stay within WhatsApp's limits | `specs/channels/delivery.spec.ts` | P2 | ✅ |
| Channels | A provider's retry gets one answer (`@redis`) | `specs/channels/retries.spec.ts` | P2 | ✅ |
| Channels | Messenger and LINE customers are named: LINE's display name, the Messenger Page conversation when Meta withholds the profile, a name given to the AI (before any email), or a teammate's edit in the inbox details, which People shows too; a contact first known by id is named on a later message, and a teammate's name survives the customer writing again in the same chat | `specs/channels/contact-names.spec.ts` | P2 | ✅ |
| Channels | WhatsApp STOP opts the number out and START turns it back on, answered without the AI; a message only mentioning stop, or a START from someone never opted out, reaches the AI | `specs/channels/opt-out.spec.ts` | P2 | ✅ |
| Channels | A WhatsApp number or Messenger Page from the customer's own Meta app (manual credentials + app secret) receives messages at its own webhook address; a wrong secret is refused; the address never takes another app's number | `specs/channels/own-meta-app.spec.ts` | P2 | ✅ |
| Channels | A WhatsApp number whose token Meta refuses is flagged, the Integrations card names it, and reconnecting or the next delivered reply clears it; a message-level refusal does not flag it | `specs/channels/needs-reconnect.spec.ts` | P2 | ✅ |
| Channels | A WhatsApp number Meta won't let send (refused register at one-click signup, a blocked WhatsApp account, or a reply failed as account locked) is flagged on the Integrations card with the fix Meta's error code calls for (add a card, request a review, reconnect); a blocked reply is marked "Meta blocked this reply" in the inbox, which shows the fix above the list; signing up again or a delivered reply clears it, and a message-level failure does not flag it | `specs/channels/cannot-send.spec.ts` | P2 | ✅ |
| Channels | A connected account no agent answers keeps its messages for the team (one "team will reply" acknowledgement, no AI, the chat in the inbox) and is flagged on its Integrations card and in its dialog ("No agent: messages wait in your inbox"); the dialog warns when the chosen agent has no knowledge; assigning one clears the warning and its messages are answered. With a single agent in the org, connecting assigns it by itself | `specs/channels/no-agent.spec.ts` | P2 | ✅ |
| Channels | Media messages; disconnect | — | P2 | ⬜ |
| Analytics | A conversation counts for its agent; the dashboard renders | `specs/analytics/analytics.spec.ts` | P2 | ✅ |
| CRM | HubSpot install, manual sync and automatic push (worker) with the lead's details | `specs/crm/hubspot.org.spec.ts` | P2 | ✅ |
| CRM | Pipedrive install (Basic-auth token exchange) and a captured lead pushed as organisation, person, lead and note | `specs/crm/pipedrive.org.spec.ts` | P2 | ✅ |
| Widget | Your conversations (redesign): two chats in one browser, the earlier one found in the list, read and continued with the agent picking up; another browser sees none | `specs/widget/conversation-history.spec.ts` | P2 | ✅ |
| Widget | Suggested for this page (redesign): a quick action set for this page comes first under its heading, one for other pages stays away | `specs/widget/page-suggestions.spec.ts` | P2 | ✅ |
| Integrations | Jira connect from Settings (real browser OAuth round trip) and the AI filing an issue in the agent's project | `specs/integrations/jira.org.spec.ts` | P2 | ✅ |
| Integrations | Shopify install and link (the org keeps its website, the storefront is allowed), a store not linked yet is told to connect, order status answered from the shop, lookup refused without the customer's email, an email alone lists nothing, a number the customer never wrote is refused (product cards, status cards, the email check and add to cart are the chat UI layer's: enterprise suite) | `specs/integrations/shopify.org.spec.ts` | P2 | ✅ |
| Visual and cross-browser widget | Widget on Firefox, WebKit, Android, iPhone; screenshots light/dark | `--project=widget-*`, `specs/visual` | P2 | ✅ (nightly) |
| Accessibility | axe on key screens (dark and light themes) and the widget: no serious findings anywhere; a per-screen baseline catches regressions | `specs/a11y` | P2 | ✅ |
| Performance | Loader/widget size budgets; reply-time budget | `specs/perf` | P2 | ✅ |
| Security basics | HttpOnly/Secure sign-in cookies; no CORS for other origins | `specs/security` | P2 | ✅ |
| Org website and API access | Changing the org's website allows the new site and revokes the old one; it never gets the sign-in cookies | `specs/security/org-domain-cors.org.spec.ts` | P2 | ✅ |
| Live-chat socket origin | The dashboard's socket signs in with its cookies; an org's website, or a `<script>`-tag (JSONP) handshake, never does (JSONP case `@one-worker`) | `specs/security/agent-socket-origin.spec.ts` | P2 | ✅ |
| Widget frame host | A signed-in dashboard user chats on a customer site with the widget framed on the cookieless frame host: its start and socket requests carry no Cookie; a frame request hopped back to a cookie host gets 421 and no widget (skipped when `E2E_WIDGET_FRAME_URL` is empty) | `specs/security/widget-frame-host.spec.ts` | P2 | ✅ |

Enterprise journeys are tracked privately in `enterprise_frontend/e2e/FEATURES.md`.
