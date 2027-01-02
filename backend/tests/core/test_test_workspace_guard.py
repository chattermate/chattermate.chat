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

Refusing, in a test workspace, what only a live workspace may do.
"""

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import shopify as shopify_api
from app.api import users as users_api
from app.core.test_workspace_guard import live_team_only, live_workspace_only
from app.models.user import User


def _user(linked: bool) -> User:
    return User(id=uuid4(), organization_id=uuid4(), linked_user_id=uuid4() if linked else None)


@pytest.mark.parametrize("guard", [live_workspace_only, live_team_only])
def test_a_seat_is_refused_and_a_live_user_passes(guard):
    live = _user(linked=False)
    assert guard(live) is live
    with pytest.raises(HTTPException) as refused:
        guard(_user(linked=True))
    assert refused.value.status_code == 403


def _guards(router, method, path):
    route = next(r for r in router.routes if r.path == path and method in r.methods)
    return {dependency.call for dependency in route.dependant.dependencies}


@pytest.mark.parametrize("router,method,path,guard", [
    (users_api.router, "POST", "", live_team_only),
    (users_api.router, "PUT", "/{user_id}", live_team_only),
    (users_api.router, "DELETE", "/{user_id}", live_team_only),
    (users_api.router, "POST", "/{user_id}/reset-password", live_team_only),
    (shopify_api.router, "POST", "/link-organization", live_workspace_only),
    (shopify_api.router, "POST", "/link-shop/{shop_id}", live_workspace_only),
])
def test_live_only_routes_carry_the_guard(router, method, path, guard):
    assert guard in _guards(router, method, path)
