/*
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

/**
 * Paid agent features: the plan flag each needs, and what its upgrade modal says.
 * `newFlag`: a flag newer than some plan rows; a plan that doesn't name it yet
 * counts as having it, as the server's feature_gate.plan_flags does.
 */
export const FEATURE_GATES = {
  workflow: {
    feature: 'workflow',
    name: 'Workflow',
    title: 'Unlock Workflow',
    description: 'Build step-by-step flows with conditions and branches.',
    bullets: ['Visual workflow builder', 'Conditions and branching', 'Multi-step automation'],
  },
  mcp: {
    feature: 'mcp_tools',
    name: 'MCP Tools',
    title: 'Unlock MCP Tools',
    description: 'Connect MCP servers so the agent can use outside tools and data.',
    bullets: ['Connect MCP servers', 'Use external tools and data'],
  },
  advanced: {
    feature: 'advanced_settings',
    name: 'Advanced Settings',
    title: 'Unlock Advanced Settings',
    description: 'Control who can chat with the agent and how much.',
    bullets: ['Rate limiting', 'Widget authentication', 'File attachments'],
  },
  'lead-capture': {
    feature: 'lead_capture',
    name: 'Lead Capture',
    title: 'Unlock Lead Capture',
    description: 'Collect and qualify visitor contact details in the chat.',
    bullets: ['Qualifying questions', 'Custom fields', 'Qualified-lead routing'],
  },
  journeys: {
    feature: 'journeys',
    name: 'Journeys',
    title: 'Unlock Journeys',
    description: 'Guide users through your app step by step, and see where they drop off.',
    bullets: ['Step-by-step guides', 'Do-it-for-me actions', 'Drop-off funnel'],
  },
  'chat-initiation': {
    feature: 'chat_initiation',
    newFlag: true,
    name: 'Greeting messages',
    title: 'Unlock Greeting Messages',
    description: 'Engage visitors with custom messages above the chat bubble.',
    bullets: ['Messages above the launcher', 'Shown before the chat opens'],
  },
  'quick-actions': {
    feature: 'quick_actions',
    newFlag: true,
    name: 'Quick actions',
    title: 'Unlock Quick Actions',
    description: 'Show one-tap questions and actions when a visitor opens the chat.',
    bullets: ['One-tap quick actions', 'Shown on every page'],
  },
  'page-suggestions': {
    feature: 'page_suggestions',
    newFlag: true,
    name: 'Page suggestions',
    title: 'Unlock Page Suggestions',
    description: 'Show quick actions only on the pages they fit, such as your product or cart pages.',
    bullets: ['Quick actions for a page path', 'Product, cart and order pages', 'Questions from that page’s help articles'],
  },
  'header-menu': {
    feature: 'header_menu',
    newFlag: true,
    name: 'Header menu',
    title: 'Unlock the Header Menu',
    description: 'Add your own options to the chat header, like talking to a person or opening your help center.',
    bullets: ['Up to six options', 'Send a message, open a link or tell your page'],
  },
  'follow-ups': {
    feature: 'follow_ups',
    newFlag: true,
    name: 'Follow-up questions',
    title: 'Unlock Follow-up Questions',
    description: 'Show up to three questions to ask next under an answer.',
    bullets: ['Suggested next questions', 'One tap to ask'],
  },
  'answer-media': {
    feature: 'rich_media',
    newFlag: true,
    name: 'Images and videos in answers',
    title: 'Unlock Images and Videos in Answers',
    description: 'Show the images and videos from your pages in AI answers. On the Pro plan and up.',
    bullets: ['Videos play in the chat', 'Only from the page behind the answer'],
  },
  'chat-videos': {
    feature: 'rich_media',
    newFlag: true,
    name: 'Videos in chat',
    title: 'Unlock Videos in Chat',
    description: 'Send and receive videos in a chat. On the Pro plan and up.',
    bullets: ['Videos play in the chat', 'From your team and your customers'],
  },
  'article-videos': {
    feature: 'rich_media',
    newFlag: true,
    name: 'Videos in help articles',
    title: 'Unlock Videos in Help Articles',
    description: 'Videos that play in help center articles are on the Pro plan and up.',
    bullets: ['YouTube, Vimeo and video files', 'Play on the page'],
  },
  'offline-message': {
    feature: 'offline_message',
    newFlag: true,
    name: 'Offline message',
    title: 'Unlock Your Own Offline Message',
    description: 'Write what customers get while the agent is Offline.',
    bullets: ['Your own words', 'On the website and every channel'],
  },
  'handover-message': {
    feature: 'handover_message',
    newFlag: true,
    name: 'Teammate joined message',
    title: 'Unlock Your Own Teammate Joined Message',
    description: 'Write what channel customers get when someone on your team takes over.',
    bullets: ['Your own words', 'On every messaging channel'],
  },
  ticketing: {
    feature: 'ai_ticketing',
    name: 'AI Ticketing',
    title: 'Unlock AI Ticketing',
    description: 'Let the agent open and investigate tickets.',
    bullets: ['AI-written tickets', 'Investigations'],
  },
  // The inbox's (the enterprise module's inbox tools). Snooze, saved replies
  // and saved views are on every catalog plan (Free caps the last two): their
  // gates only lock on a custom plan without them.
  'inbox-snooze': {
    feature: 'inbox_snooze',
    newFlag: true,
    name: 'Snooze',
    title: 'Unlock Snooze',
    description: "Snooze isn't on your plan: park a chat until later, and it comes back when the customer writes.",
    bullets: ['Snooze for an hour, a day or a week', 'Back early when the customer writes'],
  },
  'saved-replies': {
    feature: 'saved_replies',
    newFlag: true,
    name: 'Saved replies',
    title: 'Unlock Saved Replies',
    description: "Saved replies aren't on your plan: answer common questions in two keystrokes.",
    bullets: ['Type / to insert a reply', "Fills in the customer's name"],
  },
  'inbox-views': {
    feature: 'inbox_saved_views',
    newFlag: true,
    name: 'Saved views',
    title: 'Unlock Saved Views',
    description: "Saved views aren't on your plan: save the filters you use under a name.",
    bullets: ['One click back to your filters'],
  },
  'inbox-shared-views': {
    feature: 'inbox_shared_views',
    newFlag: true,
    name: 'Shared views',
    title: 'Unlock Shared Views',
    description: 'Sharing views with the team is on the Starter plan and up.',
    bullets: ['One view for the whole team', 'Change it once, everyone sees it'],
  },
  'inbox-ai': {
    feature: 'inbox_ai',
    newFlag: true,
    name: 'AI in the inbox',
    title: 'Unlock AI in the Inbox',
    description: 'AI in the inbox is on the Starter plan and up: improve a reply and refresh the summary. Each answer counts as one AI message.',
    bullets: ['Improve a reply', 'Refresh the summary'],
  },
  'inbox-export': {
    feature: 'chat_export',
    newFlag: true,
    name: 'Export conversations',
    title: 'Unlock Export',
    description: 'Exporting conversations is on the paid plans: every message, as CSV or JSON.',
    bullets: ['A row per message for a spreadsheet', 'Whole conversations as JSON'],
  },
  'inbox-ai-knowledge': {
    feature: 'help_center',
    name: 'AI help articles',
    title: 'Unlock AI Help Articles',
    description: 'AI help articles from conversations are on the Growth plan and up, with the help center.',
    bullets: ['Turns a team answer into a general FAQ', 'Leaves out the customer\'s details'],
  },
  'ticket-sync': {
    feature: 'ticket_sync',
    newFlag: true,
    name: 'Ticket solutions',
    title: 'Unlock Ticket Solutions',
    description: 'Answer a ticket with images and send it to the customer’s own system. On the Pro plan and up.',
    bullets: ['Solutions with screenshots', 'Merge duplicates', 'Turn a solution into a help article'],
  },
  'ticket-form': {
    feature: 'ticket_sync',
    newFlag: true,
    name: 'Ticket form',
    title: 'Unlock the Ticket Form',
    description: 'Add a form to the chat that turns a visitor’s report into a ticket, with screenshots. On the Pro plan and up.',
    bullets: ['Your own fields', 'Up to three screenshots', 'Opens from the chat or your own button'],
  },
  'widget-language': {
    feature: 'widget_language',
    newFlag: true,
    name: 'Widget language',
    title: 'Unlock Widget Language',
    description: 'Show the chat widget in your customers\' language. On the Growth plan and up.',
    bullets: ['13 languages, or each visitor\'s own', 'Right-to-left for Arabic', 'Every label, notice and button'],
  },
} as const

export type GateKey = keyof typeof FEATURE_GATES
