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
"""

"""Who can see which chats.

The inbox filter and the single-session access check must agree: a session that
appears in the list and 404s when opened is the bug this pins down.
"""

import pytest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.chat import ChatRepository


def _ids(rows):
    return {str(r["session_id"]) for r in rows}


def test_assigned_only_excludes_the_ai_queue(db, test_organization_id, agent_user, group, sessions):
    """Without view_unassigned_chats an agent sees only their own and their group's."""
    rows = ChatRepository(db).get_recent_chats(
        organization_id=test_organization_id,
        user_id=agent_user.id,
        user_groups=[str(group.id)],
        include_unassigned=False,
    )

    assert str(sessions["mine"].session_id) in _ids(rows)
    assert str(sessions["my_group"].session_id) in _ids(rows)
    assert str(sessions["unassigned"].session_id) not in _ids(rows)
    assert str(sessions["other_agents"].session_id) not in _ids(rows)


def test_unassigned_grant_adds_the_ai_queue_but_not_other_agents(
    db, test_organization_id, agent_user, group, sessions
):
    """The queue becomes visible; another agent's conversation stays private."""
    rows = ChatRepository(db).get_recent_chats(
        organization_id=test_organization_id,
        user_id=agent_user.id,
        user_groups=[str(group.id)],
        include_unassigned=True,
    )

    assert str(sessions["unassigned"].session_id) in _ids(rows)
    assert str(sessions["mine"].session_id) in _ids(rows)
    assert str(sessions["my_group"].session_id) in _ids(rows)
    assert str(sessions["other_agents"].session_id) not in _ids(rows)


def test_queue_only_role_sees_every_unclaimed_chat_and_nothing_owned(
    db, test_organization_id, sessions
):
    """view_unassigned_chats alone: everything nobody holds, nothing owned.

    A chat transferred to a group is still unclaimed, so it belongs to the
    queue — that is the point of the grant, not an accident of the filter.
    """
    rows = ChatRepository(db).get_recent_chats(
        organization_id=test_organization_id,
        user_id=None,
        user_groups=None,
        include_unassigned=True,
    )

    assert _ids(rows) == {
        str(sessions["unassigned"].session_id),
        str(sessions["my_group"].session_id),
    }


@pytest.mark.asyncio
async def test_session_access_matches_the_list_filter(
    db, agent_user, group, sessions
):
    """check_session_access must mirror get_recent_chats, or a listed chat 404s."""
    repo = ChatRepository(db)
    groups = [str(group.id)]

    # Without the queue grant
    assert await repo.check_session_access(sessions["mine"].session_id, agent_user.id, groups) is True
    assert await repo.check_session_access(sessions["my_group"].session_id, agent_user.id, groups) is True
    assert await repo.check_session_access(sessions["unassigned"].session_id, agent_user.id, groups) is False
    assert await repo.check_session_access(sessions["other_agents"].session_id, agent_user.id, groups) is False

    # With it, only the unclaimed one opens up
    assert await repo.check_session_access(
        sessions["unassigned"].session_id, agent_user.id, groups, include_unassigned=True) is True
    assert await repo.check_session_access(
        sessions["other_agents"].session_id, agent_user.id, groups, include_unassigned=True) is False


@pytest.mark.asyncio
async def test_no_user_id_never_matches_an_unassigned_session(db, sessions):
    """A caller with no assigned-chat grant passes user_id=None; NULL == NULL
    must not hand them every unclaimed session by accident."""
    repo = ChatRepository(db)

    assert await repo.check_session_access(
        sessions["unassigned"].session_id, None, [], include_unassigned=False) is False
    assert await repo.check_session_access(
        sessions["unassigned"].session_id, None, [], include_unassigned=True) is True


def _badges(counts):
    """The counts the navigation badges read."""
    return {key: counts[key] for key in ("open", "waiting_for_human", "assigned_to_me")}


def _open_ids(rows):
    return {str(r["session_id"]) for r in rows if r["status"] != SessionStatus.CLOSED}


@pytest.mark.parametrize("scope", [
    {"user_id": "agent", "user_groups": "group", "include_unassigned": False},
    {"user_id": "agent", "user_groups": "group", "include_unassigned": True},
    {"user_id": None, "user_groups": None, "include_unassigned": True},
    {},
])
def test_inbox_counts_cover_exactly_the_listed_chats(
    db, test_organization_id, agent_user, group, sessions, scope
):
    """The badge counts what the list shows, in every permission scope."""
    resolved = {
        "user_id": agent_user.id if scope.get("user_id") else None,
        "user_groups": [str(group.id)] if scope.get("user_groups") else None,
        "include_unassigned": scope.get("include_unassigned", False),
    }
    repo = ChatRepository(db)

    listed = repo.get_recent_chats(organization_id=test_organization_id, **resolved)
    counts = repo.get_inbox_counts(
        organization_id=test_organization_id, current_user_id=agent_user.id, **resolved
    )

    assert counts["open"] == len(_open_ids(listed))


def test_inbox_counts_split_waiting_and_mine(
    db, test_organization_id, agent_user, sessions, make_session
):
    """Waiting means nobody holds it and no AI reply is coming."""
    handed_over = make_session()
    handed_over.status = SessionStatus.TRANSFERRED
    db.commit()

    counts = ChatRepository(db).get_inbox_counts(
        organization_id=test_organization_id, current_user_id=agent_user.id
    )

    # mine, my_group, unassigned, other_agents, handed_over
    assert counts["open"] == 5
    # queued for a group, and handed over by the AI; the plain unassigned
    # session is still the AI's
    assert counts["waiting_for_human"] == 2
    assert counts["assigned_to_me"] == 1


def test_inbox_counts_treat_a_human_only_agent_as_waiting(
    db, test_organization_id, test_agent, sessions
):
    """An agent that never answers with AI leaves every unclaimed chat waiting."""
    test_agent.ai_replies_enabled = False
    db.commit()

    counts = ChatRepository(db).get_inbox_counts(organization_id=test_organization_id)

    assert counts["waiting_for_human"] == 2  # my_group and unassigned
    assert counts["assigned_to_me"] == 0  # no caller, nothing is "mine"


def test_inbox_counts_skip_closed_and_empty_sessions(
    db, test_organization_id, test_agent, customer, agent_user, sessions
):
    """Closed chats are done, and a session with no message is a page load."""
    sessions["mine"].status = SessionStatus.CLOSED
    db.add(SessionToAgent(
        session_id=uuid4(),
        organization_id=test_organization_id,
        agent_id=test_agent.id,
        customer_id=customer.id,
        status=SessionStatus.TRANSFERRED,
    ))
    db.commit()

    counts = ChatRepository(db).get_inbox_counts(
        organization_id=test_organization_id, current_user_id=agent_user.id
    )

    assert _badges(counts) == {"open": 3, "waiting_for_human": 1, "assigned_to_me": 0}


def test_inbox_counts_stay_inside_the_organization(
    db, test_organization_id, agent_user, sessions
):
    """Another organization's id counts nothing, whatever this one holds."""
    counts = ChatRepository(db).get_inbox_counts(
        organization_id=uuid4(), current_user_id=agent_user.id
    )

    assert _badges(counts) == {"open": 0, "waiting_for_human": 0, "assigned_to_me": 0}


def test_a_deleted_agents_chat_stays_listed_and_counted(
    db, test_organization_id, test_agent, customer, agent_user, sessions
):
    """A deleted agent's chat (its messages' agent is gone) stays in the list,
    and the badge counts exactly what the list shows."""
    orphan = SessionToAgent(
        session_id=uuid4(),
        organization_id=test_organization_id,
        customer_id=customer.id,
        status=SessionStatus.TRANSFERRED,
    )
    db.add(orphan)
    db.commit()
    db.add(ChatHistory(
        message="anyone there?",
        message_type="user",
        session_id=orphan.session_id,
        organization_id=test_organization_id,
        agent_id=None,
        customer_id=customer.id,
    ))
    db.commit()

    repo = ChatRepository(db)
    listed = repo.get_recent_chats(organization_id=test_organization_id)
    counts = repo.get_inbox_counts(organization_id=test_organization_id, current_user_id=agent_user.id)

    assert str(orphan.session_id) in _ids(listed)
    shown = next(c for c in listed if str(c["session_id"]) == str(orphan.session_id))
    assert shown["agent"] == {"id": None, "name": "No agent", "display_name": None,
                              "ai_replies_enabled": False}
    assert counts["open"] == len(_open_ids(listed)) == 5
    # Not in a group: the admin view counts it alongside my_group
    assert counts["waiting_for_human"] == 2


def test_an_open_chat_of_a_deleted_agent_waits_for_a_person(
    db, test_organization_id, customer, agent_user, sessions
):
    """Nobody answers it with AI any more, so it is not AI handling now."""
    before = ChatRepository(db).get_inbox_counts(
        organization_id=test_organization_id, current_user_id=agent_user.id)
    orphan = SessionToAgent(session_id=uuid4(), organization_id=test_organization_id,
                            customer_id=customer.id, status=SessionStatus.OPEN)
    db.add(orphan)
    db.commit()
    db.add(ChatHistory(message="hello?", message_type="user", session_id=orphan.session_id,
                       organization_id=test_organization_id, agent_id=None, customer_id=customer.id))
    db.commit()

    after = ChatRepository(db).get_inbox_counts(
        organization_id=test_organization_id, current_user_id=agent_user.id)

    assert after["waiting_for_human"] == before["waiting_for_human"] + 1
    assert after["ai_handling"] == before["ai_handling"]


@pytest.mark.parametrize("scope", [
    {"user_id": None, "user_groups": None, "include_unassigned": False},
    {"user_id": "agent", "user_groups": ["group"], "include_unassigned": False},
    {"user_id": "agent", "user_groups": ["group"], "include_unassigned": True},
    {"user_id": None, "user_groups": None, "include_unassigned": True},
])
def test_session_ids_hold_exactly_what_the_list_shows(db, test_organization_id, agent_user, group, sessions, scope):
    """inbox_session_ids (the enterprise export's set) and the list never disagree."""
    resolved = {
        "user_id": agent_user.id if scope["user_id"] else None,
        "user_groups": [str(group.id)] if scope["user_groups"] else None,
        "include_unassigned": scope["include_unassigned"],
    }
    repo = ChatRepository(db)

    listed = _ids(repo.get_recent_chats(organization_id=test_organization_id, **resolved))
    picked = {str(s) for s in repo.inbox_session_ids(100, test_organization_id, **resolved)}

    assert picked == listed


def test_session_ids_are_oldest_first_capped_and_narrowed_by_id(db, test_organization_id, sessions):
    repo = ChatRepository(db)
    by_age = [sessions[k].session_id for k in ("other_agents", "unassigned", "mine", "my_group")]
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for hours, session_id in enumerate(by_age):
        db.query(ChatHistory).filter(ChatHistory.session_id == session_id).update(
            {ChatHistory.created_at: start + timedelta(hours=hours)})
    db.commit()

    everything = repo.inbox_session_ids(100, test_organization_id)
    first_two = repo.inbox_session_ids(2, test_organization_id)
    picked = repo.inbox_session_ids(100, test_organization_id, session_ids=[by_age[2], uuid4()])
    elsewhere = repo.inbox_session_ids(100, uuid4())

    assert everything == by_age
    assert first_two == everything[:2]
    assert picked == [by_age[2]]
    assert elsewhere == []
