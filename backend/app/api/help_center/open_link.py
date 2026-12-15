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
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import require_permissions
from app.database import get_db
from app.models.schemas.help_center import HelpCenterOpenLink
from app.models.user import User
from app.services import help_center_gate
from app.services.help_center_settings import get_or_create_settings, live_url

router = APIRouter()


@router.post("/open-link", response_model=HelpCenterOpenLink)
async def open_link(
    current_user: User = Depends(require_permissions("manage_knowledge")),
    db: Session = Depends(get_db),
):
    row = get_or_create_settings(db, current_user.organization)
    if not row.enabled:
        raise HTTPException(status_code=400, detail="Publish the help center first.")
    site = live_url(row).rstrip("/")
    url = help_center_gate.staff_link(db, row, current_user, site)
    if url is None:
        raise HTTPException(status_code=503, detail="The help center is unavailable right now. Please try again shortly.")
    return HelpCenterOpenLink(url=url)
