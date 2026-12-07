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

Where the enterprise edition tells an organization's own people apart from
its customers on its own site (an owner trying the chat there). The core only
reports two things: the dashboard was used, and a new widget visitor turned
up, each with the client IP. Without the enterprise module both do nothing,
and a failure never touches the request that reported it.
"""

from typing import Optional
from uuid import UUID

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.enterprise_hooks import EnterpriseHookBroken, enterprise_hook
from app.core.logger import get_logger
from app.utils.client_ip import forwarded_client_ip

logger = get_logger(__name__)

_ENTERPRISE_HOOK = "app.enterprise.services.owner_marks"


def _call(name: str, db: Session, *args) -> None:
    try:
        hook = enterprise_hook(_ENTERPRISE_HOOK, name)
        if hook is not None:
            hook(db, *args)
    except EnterpriseHookBroken as e:
        logger.error(f"Owner marks unavailable: {e}")
    except Exception:
        logger.exception(f"Owner marks: {name} failed")
        db.rollback()


def note_dashboard(db: Session, request: Request, organization_id: Optional[UUID]) -> None:
    """Someone in the organization used the dashboard (signed in, or refreshed
    their session). Call after the request's own commit."""
    _call("note_dashboard", db, organization_id, forwarded_client_ip(request))


def note_visitor(db: Session, organization_id: UUID, customer_id: UUID, client_ip: Optional[str]) -> None:
    """The widget made a new customer for a visitor."""
    _call("note_visitor", db, organization_id, customer_id, client_ip)
