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

The conversation a widget's HTTP request is about, for the visitor it belongs to.
"""

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import verify_conversation_token
from app.models.session_to_agent import SessionToAgent
from app.repositories.customer import CustomerRepository
from app.repositories.session_to_agent import SessionToAgentRepository, session_in_scope
from app.services import conversation_token

BEARER = 'Bearer '


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def _is_theirs(db: Session, session: SessionToAgent, customer_id: Optional[str]) -> bool:
    """Whether the token's customer has the conversation, also once lead capture
    merged them into the person it recognised."""
    if not customer_id:
        return False
    if str(session.customer_id) == str(customer_id):
        return True
    survivor = CustomerRepository(db).resolve_merged(customer_id)
    return survivor is not None and survivor.id == session.customer_id


def visitor_conversation(db: Session, widget_id: str, session_id: str,
                         authorization: Optional[str]) -> SessionToAgent:
    """The conversation, if the bearer of this conversation token may act on it.

    The token proves who the caller is, not that the conversation is theirs:
    without the check on its customer and scope any visitor could act on another
    customer's, or on another browser's of a customer it only claimed to be.
    """
    if not authorization or not authorization.startswith(BEARER):
        raise _unauthorized("Not authenticated")
    try:
        token_data = verify_conversation_token(authorization[len(BEARER):])
    except Exception:
        token_data = None
    if not token_data:
        raise _unauthorized("Invalid token")
    if token_data.get("widget_id") != widget_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Widget mismatch")
    try:
        scope = conversation_token.conversation_scope(token_data)
    except ValueError:
        raise _unauthorized("Invalid token")

    session = SessionToAgentRepository(db).get_session(session_id)
    if not session or not _is_theirs(db, session, token_data.get("sub")) or not session_in_scope(session, scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return session
