import type { ApiClient } from './client'

export interface User {
  id: string
  email: string
  full_name: string
}

interface Role {
  id: number
  name: string
}

interface Group {
  id: string
  name: string
  users?: User[]
}

export async function roleId(api: ApiClient, name: string): Promise<number> {
  const roles = await api.get<Role[]>('/roles')
  const role = roles.find((r) => r.name === name)
  if (!role) throw new Error(`no role named '${name}' (have: ${roles.map((r) => r.name).join(', ')})`)
  return role.id
}

export interface NewUser {
  email: string
  name: string
  password: string
  role: string
  /** The user form's chat-scope toggles; omitted = the role's own scope. */
  seeAllAiChats?: boolean
  seeAllOrgChats?: boolean
}

export async function createUser(api: ApiClient, user: NewUser): Promise<User> {
  const created = await api.post<User>('/users', {
    data: {
      email: user.email, full_name: user.name, password: user.password, role_id: await roleId(api, user.role),
      see_all_ai_chats: user.seeAllAiChats, see_all_org_chats: user.seeAllOrgChats,
    },
  })
  return { ...created, id: String(created.id) }
}

/** Sets the signed-in user's own Online/Offline status, as the dashboard switch does. */
export async function setOwnStatus(api: ApiClient, userId: string, online: boolean): Promise<void> {
  await api.post(`/users/${userId}/status`, { data: { is_online: online } })
}

/** Whether the signed-in user is shown Online to the team (handovers reach them). */
export async function isOnline(api: ApiClient): Promise<boolean> {
  return (await api.get<{ is_online: boolean }>('/users/me')).is_online
}

/**
 * Whether handovers can reach the user now, as the Team page shows it: switched
 * Online, and their dashboard still heard from or their phone app opened
 * recently. Read with an admin client.
 */
export async function isAvailable(api: ApiClient, userId: string): Promise<boolean> {
  const overview = await api.get<{ agents: { id: string; is_online: boolean }[] }>('/users/team-overview')
  return overview.agents.find((a) => a.id === userId)?.is_online ?? false
}

/**
 * Registers a push device for the signed-in user, as the dashboard does on
 * load: `phone` for a touch-screen phone, which push reaches after it locks
 * and the dashboard heartbeat stops.
 */
export async function registerPushDevice(api: ApiClient, token: string, { phone }: { phone: boolean }): Promise<void> {
  await api.post('/users/token/fcm-token', { data: { token, is_phone: phone } })
}

/** A new group with `members`. */
export async function createGroup(api: ApiClient, name: string, members: User[]): Promise<string> {
  const group = await api.post<Group>('/groups', { data: { name } })
  for (const member of members) await api.post(`/groups/${group.id}/users/${member.id}`)
  return String(group.id)
}

export async function deleteGroup(api: ApiClient, groupId: string): Promise<void> {
  await api.delete(`/groups/${groupId}`)
}

/** Removes a teammate from the org, as the Team page's delete does. */
export async function removeUser(api: ApiClient, userId: string): Promise<void> {
  await api.delete(`/users/${userId}`)
}

/** Creates the user unless one with that email exists — setup reruns against a reused DB. */
export async function ensureUser(
  api: ApiClient,
  user: NewUser,
): Promise<User> {
  const existing = (await api.get<User[]>('/users')).find((u) => u.email === user.email)
  if (existing) return { ...existing, id: String(existing.id) }
  return createUser(api, user)
}

export async function ensureGroup(api: ApiClient, name: string, members: User[]): Promise<string> {
  const groups = await api.get<Group[]>('/groups')
  const group = groups.find((g) => g.name === name) ?? (await api.post<Group>('/groups', { data: { name } }))
  const memberIds = new Set((group.users ?? []).map((u) => String(u.id)))
  for (const member of members) {
    if (!memberIds.has(member.id)) await api.post(`/groups/${group.id}/users/${member.id}`)
  }
  return String(group.id)
}
