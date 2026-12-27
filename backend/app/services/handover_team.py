"""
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

Who a chat goes to when it is handed over. The agent's teams, when one has
someone in it. Without a team, or with only empty ones, everyone who can answer
unassigned chats: a switched-on handover must always reach a person.
"""

from typing import Iterable, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.user import User, UserGroup
from app.repositories.group import GroupRepository
from app.repositories.user import UserRepository
from app.utils.uuids import as_uuid

# A chat in no group's queue belongs to whoever could open it from the inbox
UNASSIGNED_CHAT_VIEWERS = (
    "view_all_chats",
    "manage_all_chats",
    "view_unassigned_chats",
    "super_admin",
)


def unassigned_chat_viewers(db: Session, organization_id: UUID | str) -> List[User]:
    return UserRepository(db).get_users_with_any_permission(organization_id, UNASSIGNED_CHAT_VIEWERS)


def active_members(group: Optional[UserGroup]) -> List[User]:
    return [user for user in group.users if user.is_active] if group else []


def staffed_groups(db: Session, group_ids: Iterable[UUID | str]) -> List[UserGroup]:
    """Those of the groups with an active member, in the given order."""
    groups = GroupRepository(db)
    return [group for group in (groups.get_group_with_users(as_uuid(id_)) for id_ in group_ids) if active_members(group)]


def handover_people(db: Session, organization_id: UUID | str, group_ids: Iterable[UUID | str]) -> List[User]:
    """Everyone a chat for these groups goes to, each once."""
    members = {user.id: user for group in staffed_groups(db, group_ids) for user in active_members(group)}
    return list(members.values()) or unassigned_chat_viewers(db, organization_id)
