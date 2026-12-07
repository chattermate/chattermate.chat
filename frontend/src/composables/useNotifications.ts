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

import { computed, onMounted } from 'vue'
import { useRouter, type Router } from 'vue-router'
import { onMessage, type MessagePayload } from 'firebase/messaging'
import { toast } from 'vue-sonner'
import {
  requestNotificationPermission,
  refreshFCMToken,
  getMessagingIfSupported,
  notificationPermission,
} from '@/services/firebase'
import { SW_MESSAGE, CONVERSATIONS_PATH, conversationSessionUrl } from '@/pwa/pushContract'
import mitt from '@/utils/emitter'
import { onSignedOut } from '@/utils/sessionEvents'

// Match backend NotificationType enum
enum NotificationType {
  KNOWLEDGE_PROCESSED = 'knowledge_processed',
  KNOWLEDGE_FAILED = 'knowledge_failed',
  SYSTEM = 'system',
  CHAT = 'chat'
}

// Module-level guards: every view mounts its own DashboardLayout (and thus
// this composable), so per-mount attachment would stack a new SW message
// listener + FCM onMessage subscription on every route change — one push
// would then toast once per navigation.
let listenersAttached = false
let tokenRefreshed = false
// Logout deletes this browser's FCM subscription, and signing in again in the
// same tab is a page change, not a reload: the next sign-in must mint anew.
onSignedOut(() => { tokenRefreshed = false })

// The app's router, captured by the first useNotifications() call (the
// dashboard layout), so enableNotifications can run from any surface's button.
let router: Router | null = null

const hasPermission = computed(() => notificationPermission.value === 'granted')

// A payload that references a conversation gets an "Open" action on its toast
const sessionAction = (payload: MessagePayload) => {
  const sessionId = payload.data?.session_id
  if (!sessionId) return undefined
  return {
    label: 'Open',
    onClick: () => router?.push(conversationSessionUrl(sessionId))
  }
}

// You're reading that conversation right now: its new message is on screen
const isShowing = (sessionId?: string) => {
  const route = router?.currentRoute.value
  return !!sessionId && document.visibilityState === 'visible' &&
    route?.path === CONVERSATIONS_PATH && route.query.session === sessionId
}

const handleNewNotification = (payload: MessagePayload) => {
  const notifType = payload.data?.type?.toLowerCase() || 'default'
  // Backend sends data-only messages (title/body inside data) so the SW SDK
  // doesn't auto-display duplicates; keep notification?. as a fallback.
  const title = payload.data?.title || payload.notification?.title
  const body = payload.data?.body || payload.notification?.body

  // Handle different notification types
  switch (notifType) {
    case NotificationType.KNOWLEDGE_PROCESSED:
      toast.success(title || 'Knowledge Processing Complete', {
        description: body,
        duration: 5000,
        position: 'top-right'
      })
      // Emit event to refresh knowledge grid
      mitt.emit('knowledge-updated')
      break

    case NotificationType.KNOWLEDGE_FAILED:
      toast.error(title || 'Knowledge Processing Failed', {
        description: body,
        duration: 8000,
        position: 'top-right'
      })
      break

    case NotificationType.SYSTEM:
      toast(title || 'System Notification', {
        description: body,
        duration: 5000,
        position: 'top-right',
        action: sessionAction(payload)
      })
      break

    case NotificationType.CHAT:
      if (isShowing(payload.data?.session_id)) break
      toast(title || 'New Chat Message', {
        description: body,
        duration: 5000,
        position: 'top-right',
        action: sessionAction(payload)
      })
      break

    default:
      toast(title || 'New Notification', {
        description: body,
        duration: 5000,
        position: 'top-right'
      })
  }
}

const listenForBgNotification = () => {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', (event) => {
      if (event.data?.eventType === SW_MESSAGE.BACKGROUND_NOTIFICATION) {
        handleNewNotification(event.data)
      }
      // SW notificationclick fallback for tabs it can't navigate() itself.
      // Pin the target to the inbox — never route to an arbitrary string
      // from a message event.
      if (
        event.data?.eventType === SW_MESSAGE.OPEN_CONVERSATION &&
        typeof event.data.url === 'string' &&
        event.data.url.startsWith(CONVERSATIONS_PATH)
      ) {
        router?.push(event.data.url)
      }
    })
  }
}

const setFcmMessagingListener = async () => {
  const messaging = await getMessagingIfSupported()
  if (!messaging) return
  onMessage(messaging, (payload) => {
    handleNewNotification(payload)
  })
}

// Attach listeners — safe on mount, guarded to run once per app load. Does
// NOT ask for permission: on iOS a permission request outside a user gesture
// silently fails, so the request lives behind an explicit button
// (EnablePushPrompt, the push-off notices → enableNotifications).
const startListening = async () => {
  try {
    if (!hasPermission.value) return
    if (!listenersAttached) {
      listenersAttached = true
      listenForBgNotification()
      await setFcmMessagingListener()
    }

    // Already-granted users never see the enable prompt again, so this is
    // the only path that re-binds their FCM token to the current service
    // worker (the old firebase-messaging-sw.js one dies on upgrade).
    if (!tokenRefreshed) {
      tokenRefreshed = true
      refreshFCMToken()
    }
  } catch (err) {
    console.error('Error initializing notification listeners:', err)
  }
}

const enable = async (): Promise<boolean> => {
  const granted = await requestNotificationPermission()
  if (granted) {
    // Token was just minted — don't mint again from startListening
    tokenRefreshed = true
    await startListening()
  } else if (hasPermission.value) {
    // Permission granted but token registration failed — surface it
    toast.error("Couldn't enable notifications. Refresh and try again.")
  }
  return granted
}

// Granting at the prompt also fires the permission-change event, which enables
// too (usePushStatus): both share the one run instead of registering twice.
let enabling: Promise<boolean> | null = null

/** Gesture-driven: prompt for permission, register the FCM token, then listen. */
export const enableNotifications = (): Promise<boolean> =>
  (enabling ??= enable().finally(() => { enabling = null }))

export function useNotifications() {
  router ??= useRouter()

  onMounted(() => {
    startListening()
  })

  return {
    hasPermission,
    enableNotifications,
  }
}
