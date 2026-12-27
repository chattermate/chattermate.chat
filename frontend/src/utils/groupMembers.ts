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

import type { User, UserGroup } from '@/types/user'

/** The group's people whose account is on; undefined when its members weren't loaded. */
export function activeMembers(group: Pick<UserGroup, 'users'>): User[] | undefined {
  return group.users?.filter((user) => user.is_active !== false)
}

/** A group we have no member list for counts as staffed: better no warning than a wrong one. */
export function hasActiveMember(group: Pick<UserGroup, 'users'>): boolean {
  return activeMembers(group)?.length !== 0
}
