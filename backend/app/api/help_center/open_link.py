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

"Open help center" from the dashboard. A public site opens at its own URL. A
site an installed access gate keeps private opens through a link the gate
makes for this staff member, so staff need no account wherever visitors sign in.

Any member of the org may ask: a site limited to the org's own team sends its
visitors here (through the dashboard's sign-in) to be let in.
"""

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.database import get_db
from app.models.schemas.help_center import HelpCenterOpenLink, HelpCenterOpenLinkRequest
from app.models.user import User
from app.repositories.help_center import HelpCenterRepository
from app.services import help_center_gate
from app.services.help_center_settings import reachable_url

router = APIRouter()

NOT_PUBLISHED = "Publish the help center first."
OTHER_WORKSPACE = "This help center belongs to another workspace. Sign in with an account from that workspace."
UNAVAILABLE = "The help center is unavailable right now. Please try again shortly."


@router.post("/open-link", response_model=HelpCenterOpenLink)
async def open_link(
    payload: Optional[HelpCenterOpenLinkRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    request = payload or HelpCenterOpenLinkRequest()
    row = HelpCenterRepository(db).get_by_org(current_user.organization_id)
    if request.help_center_id and (row is None or row.id != request.help_center_id):
        raise HTTPException(status_code=403, detail=OTHER_WORKSPACE)
    if row is None or not row.enabled:
        raise HTTPException(status_code=400, detail=NOT_PUBLISHED)
    # Not a custom domain still waiting for its certificate: the link would fail
    site = reachable_url(row)
    url = help_center_gate.staff_link(db, row, current_user, site, request.return_to)
    if url is None:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    return HelpCenterOpenLink(url=url)
