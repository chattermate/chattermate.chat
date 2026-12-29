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

A visitor uploading a file for their next message.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import file_upload as file_upload_router
from app.api import widget_files
from app.core.security import create_conversation_token
from app.database import get_db
from app.models.chat_history import ChatHistory
from app.models.file_attachment import FileAttachment
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.services import shared_file_links

CONTENT = b"%PDF-1.7" + b"\x00" * 32
BROWSER_KEY = "browser-a"


@pytest.fixture
def client(db, monkeypatch) -> TestClient:
    app = FastAPI()
    app.include_router(widget_files.router, prefix="/api/v1/widgets")
    app.include_router(file_upload_router.router, prefix="/api/v1/files")
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr("app.services.file_upload_service.settings", MagicMock(S3_FILE_STORAGE=True))
    monkeypatch.setattr("app.services.file_upload_service.upload_file_to_s3",
                        AsyncMock(return_value="/api/v1/uploads/chat_attachments/org/guide.pdf"))
    return TestClient(app)


@pytest.fixture
def session(db, test_customer, test_agent) -> SessionToAgent:
    test_agent.allow_attachments = True
    row = SessionToAgent(session_id=uuid4(), customer_id=test_customer.id, agent_id=test_agent.id,
                         organization_id=test_customer.organization_id, status=SessionStatus.OPEN,
                         conversation_key=BROWSER_KEY)
    db.add(row)
    db.commit()
    return row


@pytest.fixture
def person_replied(db, session, test_agent, test_customer):
    db.add(ChatHistory(session_id=session.session_id, customer_id=test_customer.id, agent_id=test_agent.id,
                       organization_id=session.organization_id, message="Hi", message_type="agent"))
    db.commit()


def _token(widget, customer_id, key=BROWSER_KEY):
    return {"Authorization": "Bearer " + create_conversation_token(
        widget_id=str(widget.id), customer_id=str(customer_id), ckey=key)}


def _upload(client, widget, session, headers, content=CONTENT, name="guide.pdf", type_="application/pdf"):
    return client.post(f"/api/v1/widgets/{widget.id}/files?session_id={session.session_id}",
                       files={"file": (name, content, type_)}, headers=headers)


@pytest.fixture
def auth(test_widget, test_customer):
    return _token(test_widget, test_customer.id)


def test_a_visitor_uploads_and_takes_back_a_file(client, db, test_widget, session, person_replied, auth):
    response = _upload(client, test_widget, session, auth)
    assert response.status_code == 201, response.text
    assert set(response.json()) == {"id", "filename", "content_type", "file_size"}

    removed = client.delete(
        f"/api/v1/widgets/{test_widget.id}/files/{response.json()['id']}?session_id={session.session_id}",
        headers=auth)
    assert removed.status_code == 204
    assert db.query(FileAttachment).count() == 0


def test_the_ai_alone_takes_no_files(client, test_widget, session, auth):
    assert _upload(client, test_widget, session, auth).status_code == 403


def test_a_chat_waiting_for_a_person_takes_no_files(client, db, test_widget, session, auth):
    session.status = SessionStatus.TRANSFERRED
    db.commit()
    assert _upload(client, test_widget, session, auth).status_code == 403


def test_a_person_who_joined_takes_files_before_replying(client, db, test_widget, test_user, session, auth):
    """The widget offers files as soon as a teammate joins."""
    session.user_id = test_user.id
    db.commit()
    assert _upload(client, test_widget, session, auth).status_code == 201


def test_a_closed_chat_takes_no_files_whoever_held_it(client, db, test_widget, test_user, session, auth):
    session.user_id = test_user.id
    session.status = SessionStatus.CLOSED
    db.commit()
    assert _upload(client, test_widget, session, auth).status_code == 409


def test_an_agent_that_takes_no_files_gets_none(client, db, test_widget, test_agent, session, person_replied, auth):
    test_agent.allow_attachments = False
    db.commit()
    assert _upload(client, test_widget, session, auth).status_code == 403


def test_a_closed_chat_takes_no_files(client, db, test_widget, session, person_replied, auth):
    session.status = SessionStatus.CLOSED
    db.commit()
    assert _upload(client, test_widget, session, auth).status_code == 409


def test_a_web_page_named_as_a_document_is_refused(client, db, test_widget, session, person_replied, auth):
    response = _upload(client, test_widget, session, auth, content=b"<script>alert(1)</script>")
    assert response.status_code == 422
    assert db.query(FileAttachment).count() == 0


def test_a_script_can_not_keep_uploading(client, db, test_widget, session, person_replied, auth, monkeypatch):
    monkeypatch.setattr(widget_files, "UPLOADS_PER_WINDOW", 2)
    # A refused file counts too: it was read to be checked
    assert _upload(client, test_widget, session, auth, content=b"not a pdf").status_code == 422
    assert _upload(client, test_widget, session, auth).status_code == 201

    refused = _upload(client, test_widget, session, auth)
    assert refused.status_code == 429
    assert refused.json()["detail"] == widget_files.TOO_MANY_UPLOADS
    assert db.query(FileAttachment).count() == 1


def test_only_the_visitor_of_the_conversation_uploads_to_it(client, test_widget, test_customer, session,
                                                           person_replied):
    assert _upload(client, test_widget, session, {}).status_code == 401
    assert _upload(client, test_widget, session, {"Authorization": "Bearer junk"}).status_code == 401
    # Another customer, and another browser of the same one
    assert _upload(client, test_widget, session, _token(test_widget, uuid4())).status_code == 404
    assert _upload(client, test_widget, session, _token(test_widget, test_customer.id, "browser-b")).status_code == 404


def test_a_token_of_another_widget_is_refused(client, test_widget, test_customer, session, person_replied):
    other = type("W", (), {"id": "another-widget"})
    assert _upload(client, test_widget, session, _token(other, test_customer.id)).status_code == 403


# ---- The link a customer on a messaging channel opens ----

@pytest.fixture
def attachment(db, session) -> FileAttachment:
    row = FileAttachment(file_url="/api/v1/uploads/chat_attachments/org/guide.pdf", filename="guide.pdf",
                         content_type="application/pdf", file_size=9, organization_id=session.organization_id)
    db.add(row)
    db.commit()
    return row


def _path(link: str) -> str:
    return link[link.index("/api/v1/"):]


def test_a_shared_link_leads_to_a_fresh_storage_link(client, attachment):
    response = client.get(_path(shared_file_links.shared_file_link(attachment.id)), follow_redirects=False)
    assert response.status_code == 307
    assert "chat_attachments/org/guide.pdf" in response.headers["location"]
    assert "sig=" in response.headers["location"]
    assert response.headers["cache-control"] == "no-store"


def test_a_shared_link_opens_only_its_own_file(client, attachment):
    link = _path(shared_file_links.shared_file_link(attachment.id + 1))
    assert client.get(link.replace(f"/shared/{attachment.id + 1}", f"/shared/{attachment.id}")).status_code == 403
    assert client.get(f"/api/v1/files/shared/{attachment.id}").status_code == 403
    assert client.get(link).status_code == 404


def test_a_shared_link_ends(client, attachment, monkeypatch):
    link = _path(shared_file_links.shared_file_link(attachment.id))
    later = shared_file_links.time.time() + shared_file_links.SHARED_FOR.total_seconds() + 1
    monkeypatch.setattr(shared_file_links.time, "time", lambda: later)
    assert client.get(link).status_code == 403


def test_a_shared_link_with_its_date_moved_is_refused(client, attachment):
    link = _path(shared_file_links.shared_file_link(attachment.id))
    exp = link.split("exp=")[1].split("&")[0]
    assert client.get(link.replace(exp, str(int(exp) + 1))).status_code == 403
