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

Where an installed enterprise module tells the core about test workspaces:
a workspace linked to a live one, for trying an integration before it goes
live. The community edition has none, so every answer here is "no" and every
notice does nothing.

A broken hook is logged and answered as "not a test workspace": the test
workspace's own plan already turns off what it must not have, so this never
puts limits on a live workspace by mistake.
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.enterprise_hooks import EnterpriseHookBroken, enterprise_hook
from app.core.logger import get_logger

logger = get_logger(__name__)

_ENTERPRISE_HOOK = "app.enterprise.services.test_workspace_hooks"

# The widget message type of a test workspace's limit notice
TEST_WORKSPACE_LIMIT = "test_workspace_limit"


def _hook(name: str):
    try:
        return enterprise_hook(_ENTERPRISE_HOOK, name)
    except EnterpriseHookBroken as e:
        logger.error(f"Test workspace hook unavailable: {e}")
        return None


def is_test_workspace(db: Session, organization_id: Optional[UUID | str]) -> bool:
    """True when the organization is a test workspace. Takes the id as a
    string too (a socket session keeps it as one)."""
    if organization_id is None:
        return False
    try:
        organization_id = organization_id if isinstance(organization_id, UUID) else UUID(str(organization_id))
    except ValueError:
        return False
    hook = _hook("is_test_workspace")
    if hook is None:
        return False
    try:
        return bool(hook(db, organization_id))
    except Exception:
        logger.exception(f"Test workspace check failed for org {organization_id}")
        return False


def member_deactivated(db: Session, user_id: UUID) -> None:
    """A live member was deactivated: their seats in a test workspace go too.
    Runs in the caller's transaction, so it raises rather than half-applying."""
    hook = _hook("member_deactivated")
    if hook is not None:
        hook(db, user_id)


def member_deleted(db: Session, user_id: UUID) -> None:
    """A live member is about to be deleted: their seats in a test workspace
    are unlinked and switched off first, keeping the seat's history (chats,
    notes) without a way in. Runs in the caller's transaction."""
    hook = _hook("member_deleted")
    if hook is not None:
        hook(db, user_id)


def _answer(name: str, *args, default=None):
    """What an enterprise hook says, or `default` when there is none or it
    fails: these never block a live workspace."""
    hook = _hook(name)
    if hook is None:
        return default
    try:
        return hook(*args)
    except Exception:
        logger.exception(f"Test workspace hook {name} failed")
        return default


def allowed_domains_refusal(db: Session, organization_id: UUID | str, domains: List[str]) -> Optional[str]:
    """Why a test workspace's widget may not list these domains, or None.
    Only asked for a test workspace."""
    if not is_test_workspace(db, organization_id):
        return None
    return _answer("allowed_domains_refusal", db, UUID(str(organization_id)), domains)


def new_conversation_refusal(db: Session, organization_id: UUID | str) -> Optional[str]:
    """What to tell a visitor whose first message would start a conversation
    over the test workspace's daily limit, or None when it may start."""
    if not is_test_workspace(db, organization_id):
        return None
    return _answer("new_conversation_refusal", db, UUID(str(organization_id)))


def ai_off_notice(db: Session, organization_id: UUID | str) -> Optional[str]:
    """What a test workspace tells a visitor when its plan stops the AI (its
    monthly replies used up, or it's frozen), in place of the usual "the team
    will reply" notice: nobody answers in a test workspace."""
    if not is_test_workspace(db, organization_id):
        return None
    return _answer("ai_off_notice", db, UUID(str(organization_id)))
