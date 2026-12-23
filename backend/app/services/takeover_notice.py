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

The note a visitor's widget shows when a person takes their chat over.
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.core.s3 import sign_s3_url_stable
from app.repositories.session_to_agent import SessionToAgentRepository
from app.repositories.user import UserRepository


def takeover_notice(db: Session, socket_session: Optional[dict], session_id) -> Optional[dict]:
    """What the visitor's widget is told when a person takes their chat over,
    or None when the agent socket may not announce it.

    Only the person the conversation is assigned to, in its organization, may
    announce it, and the name and picture come from their own record: never
    from what the dashboard sent, which anyone signed in could make up."""
    if not socket_session or not isinstance(session_id, str) or not session_id:
        return None
    user_id = socket_session.get('user_id')
    org_id = socket_session.get('organization_id')
    if not user_id or not org_id:
        return None

    conversation = SessionToAgentRepository(db).get_session(session_id)
    if (conversation is None
            or str(conversation.user_id) != str(user_id)
            or str(conversation.organization_id) != str(org_id)):
        return None

    user = UserRepository(db).get_user(str(user_id))
    if user is None or not user.is_active or str(user.organization_id) != str(org_id):
        return None

    return {
        'session_id': str(conversation.session_id),
        'user_name': user.full_name,
        # Signed on the way out, as the widget's human-agent header is
        'profile_picture': sign_s3_url_stable(user.profile_pic) if user.profile_pic else '',
    }
