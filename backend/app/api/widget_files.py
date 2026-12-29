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

A visitor's files, uploaded ahead of the message that sends them.

Images and documents can travel inside a chat message; a larger file can not, and
comes this way (see app.services.held_uploads).
"""

from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.schemas.held_upload import HeldUpload
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.agent import AgentRepository
from app.services.held_uploads import Uploader, UploadRefused, drop_held_upload, hold_upload
from app.services.public_rate_limit import allow_request
from app.services.visitor_attachments import attachment_refusal, attachment_types
from app.services.visitor_conversation import visitor_conversation

router = APIRouter()

CHAT_CLOSED = "This chat has ended"

# Per conversation: far more than anybody sends by hand, but a script can't
# keep pushing large files through storage
UPLOADS_PER_WINDOW = 20
UPLOAD_WINDOW_SECONDS = 600
TOO_MANY_UPLOADS = "Too many files at once. Try again in a few minutes."


def _uploader(session: SessionToAgent) -> Uploader:
    return Uploader(session.organization_id, customer_id=session.customer_id)


@router.post("/{widget_id}/files", response_model=HeldUpload, status_code=status.HTTP_201_CREATED)
async def upload_visitor_file(
    widget_id: str,
    session_id: str,
    file: UploadFile = File(...),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Upload a file for the visitor's next message in this conversation."""
    session = visitor_conversation(db, widget_id, session_id, authorization)
    if session.status == SessionStatus.CLOSED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CHAT_CLOSED)
    agent = AgentRepository(db).get_agent(session.agent_id)
    refusal = attachment_refusal(db, agent, session.session_id)
    if refusal:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=refusal)
    if not allow_request(f"visitor_upload:{session.session_id}", UPLOADS_PER_WINDOW, UPLOAD_WINDOW_SECONDS):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=TOO_MANY_UPLOADS)
    try:
        return await hold_upload(db, _uploader(session), file, attachment_types(db, session.organization_id, agent))
    except UploadRefused as refused:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(refused))


@router.delete("/{widget_id}/files/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_visitor_file(
    widget_id: str,
    upload_id: int,
    session_id: str,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Take back a file that wasn't sent."""
    session = visitor_conversation(db, widget_id, session_id, authorization)
    await drop_held_upload(db, _uploader(session), upload_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
