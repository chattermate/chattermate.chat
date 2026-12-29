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

Who a handed-over chat goes to: the agent's team, or, with no team or an empty
one, everyone who can answer unassigned chats.
"""
from uuid import uuid4

import pytest

from app.models.permission import Permission
from app.models.role import Role
from app.models.user import User, UserGroup
from app.services.handover_team import handover_people, staffed_groups


@pytest.fixture
def owner(db, test_organization):
    """Someone who can open unassigned chats, in no team."""
    role = Role(name="Owner", organization_id=test_organization.id)
    role.permissions = [Permission(name="view_all_chats"), Permission(name="view_unassigned_chats")]
    user = User(id=uuid4(), organization_id=test_organization.id, email="owner@example.com",
                full_name="Olive Owner", hashed_password="x", is_active=True, role=role)
    db.add(user)
    db.commit()
    return user


def _group(db, organization, *users):
    group = UserGroup(id=uuid4(), name=f"Team {uuid4()}", organization_id=organization.id)
    group.users.extend(users)
    db.add(group)
    db.commit()
    return group


def test_a_team_with_someone_in_it_gets_its_chats(db, test_organization, test_user, owner):
    team = _group(db, test_organization, test_user)
    assert handover_people(db, test_organization.id, [team.id]) == [test_user]


def test_with_no_team_everyone_who_can_answer_gets_them(db, test_organization, test_user, owner):
    # test_user's role opens no chats, so it isn't one of them
    assert handover_people(db, str(test_organization.id), []) == [owner]


@pytest.mark.parametrize("member_left", [True, False])
def test_an_empty_team_falls_back_too(db, test_organization, test_user, owner, member_left):
    team = _group(db, test_organization, *([test_user] if member_left else []))
    test_user.is_active = False
    db.commit()
    assert staffed_groups(db, [team.id]) == []
    assert handover_people(db, test_organization.id, [str(team.id)]) == [owner]


def test_someone_in_two_teams_is_asked_once(db, test_organization, test_user):
    teams = [_group(db, test_organization, test_user), _group(db, test_organization, test_user)]
    assert handover_people(db, test_organization.id, [t.id for t in teams]) == [test_user]


def test_the_first_team_with_someone_in_it_is_chosen(db, test_organization, test_user):
    empty, staffed = _group(db, test_organization), _group(db, test_organization, test_user)
    assert staffed_groups(db, [empty.id, uuid4(), staffed.id]) == [staffed]
