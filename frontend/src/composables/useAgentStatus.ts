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

import { computed, ref, type InjectionKey, type Ref } from 'vue'
import { toast } from 'vue-sonner'
import { updateUserStatus } from '@/services/users'
import { userService } from '@/services/user'
import type { User } from '@/types/user'
import { choseOffline, rememberChoice } from '@/utils/offlineChoice'

export const STATUS_CHANGE_FAILED = 'Could not change your status. Try again.'

// Coming back is checked once per page load, not on every page's layout mount.
let returnHandled = false

/** Test hook: forget that this page load already came back online. */
export function resetReturnCheck() {
  returnHandled = false
}

/**
 * The signed-in agent's online/offline availability: one copy of the logic for
 * the header pill, the sidebar account menu and the mobile More sheet.
 *
 * The change is applied only once the server accepts it, so the UI never shows
 * a status other agents and the router do not see. A second click while a
 * change is in flight is ignored.
 */
export function useAgentStatus(currentUser: Ref<User | null>) {
  const statusUpdating = ref(false)
  const isOnline = computed(() => !!currentUser.value?.is_online)

  const applyStatus = async (online: boolean, { quiet = false } = {}) => {
    const user = currentUser.value
    if (!user?.id || statusUpdating.value) return

    statusUpdating.value = true
    try {
      await updateUserStatus(user.id, online)
      const updated = { ...user, is_online: online, last_seen: new Date().toISOString() } as User
      currentUser.value = updated
      userService.setCurrentUser(updated)
    } catch (error) {
      console.error('Failed to update status:', error)
      if (!quiet) toast.error(STATUS_CHANGE_FAILED)
    } finally {
      statusUpdating.value = false
    }
  }

  /** The agent's own switch: remembered, so a return visit keeps it. */
  const setOnline = async (online: boolean) => {
    const userId = currentUser.value?.id
    await applyStatus(online)
    if (userId && currentUser.value?.is_online === online) rememberChoice(userId, online)
  }

  const toggleOnline = () => setOnline(!isOnline.value)

  /**
   * Opening the dashboard means they're here: show them available, unless they
   * switched themselves offline. Sent even when the stored copy says online,
   * since that copy can be stale (signed out elsewhere). Once per page load.
   */
  const comeOnlineOnReturn = async () => {
    const userId = currentUser.value?.id
    if (returnHandled || !userId) return
    returnHandled = true
    if (choseOffline(userId)) return
    await applyStatus(true, { quiet: true })
  }

  return { isOnline, statusUpdating, setOnline, toggleOnline, comeOnlineOnReturn }
}

export type AgentStatus = ReturnType<typeof useAgentStatus>

/**
 * DashboardLayout provides its copy to the page inside it, so a page that
 * shows the status too (the inbox's views pane) changes the same one the
 * sidebar shows, instead of a second copy that drifts.
 */
export const AGENT_STATUS_KEY: InjectionKey<AgentStatus> = Symbol('agentStatus')
