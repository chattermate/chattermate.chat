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



import { inject, onBeforeUnmount, onMounted, provide, ref, shallowRef, type InjectionKey, type Ref, type ShallowRef } from 'vue'

/** The reply being written, as the details panel's help center reaches it. */
export interface ReplyTarget {
  /** You hold the chat and may send: text can go into the reply */
  ready: Readonly<Ref<boolean>>
  /** Puts text into the reply at its caret (switching from a note to the reply) */
  insert: (text: string) => Promise<void>
}

/**
 * The inbox's link between the reply box and the help center in the details
 * panel, which are not parent and child. InboxShell provides it; the composer
 * registers its reply; the panel's section adds to it; the composer's button
 * asks for the panel open at the help center.
 */
export interface InboxHelpCenter {
  reply: ShallowRef<ReplyTarget | null>
  /** The section should come into view with its search focused */
  focusRequested: Ref<boolean>
  /** Opens the details panel at the help center */
  open: () => void
}

export const INBOX_HELP_CENTER: InjectionKey<InboxHelpCenter> = Symbol('inboxHelpCenter')

/** For InboxShell: `openDetails` shows the details panel if it is closed. */
export function provideInboxHelpCenter(openDetails: () => void): InboxHelpCenter {
  const focusRequested = ref(false)
  const helpCenter: InboxHelpCenter = {
    reply: shallowRef(null),
    focusRequested,
    open() {
      openDetails()
      focusRequested.value = true
    },
  }
  provide(INBOX_HELP_CENTER, helpCenter)
  return helpCenter
}

export function useInboxHelpCenter(): InboxHelpCenter | null {
  return inject(INBOX_HELP_CENTER, null)
}

/** For the composer: its reply is the target while it is mounted. */
export function useReplyTarget(target: ReplyTarget): void {
  const helpCenter = useInboxHelpCenter()
  if (!helpCenter) return
  onMounted(() => { helpCenter.reply.value = target })
  onBeforeUnmount(() => {
    // A newer composer (the next chat) may already have taken its place
    if (helpCenter.reply.value === target) helpCenter.reply.value = null
  })
}
