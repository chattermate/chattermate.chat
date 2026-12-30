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

Refusing, in a test workspace, what only a live workspace may do: change its
team (managed from the live workspace), or connect a real store.
"""

from fastapi import Depends, HTTPException, status

from app.core.auth import get_current_user
from app.models.user import User

TEAM_FROM_LIVE = "Manage the test workspace's team from your live workspace."
LIVE_ONLY = "This isn't available in a test workspace. Use your live workspace."


def refuse_in_test_workspace(user: User, message: str = LIVE_ONLY) -> None:
    """403 when `user` is signed in to a test workspace: its seats are the
    only users there, so no database lookup is needed."""
    if user.is_linked_member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)


def live_workspace_only(current_user: User = Depends(get_current_user)) -> User:
    """Route dependency: refuses anyone signed in to a test workspace."""
    refuse_in_test_workspace(current_user)
    return current_user


def live_team_only(current_user: User = Depends(get_current_user)) -> User:
    refuse_in_test_workspace(current_user, TEAM_FROM_LIVE)
    return current_user

