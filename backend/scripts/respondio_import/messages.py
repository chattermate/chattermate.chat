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

Respond.io message history as closed ChatterMate conversations.

Neither export says where one conversation ends and the next begins, so a
contact's messages are split wherever they went quiet for longer than the
gap (a day by default). Each part becomes a closed conversation marked
imported: the inbox labels it "Imported", reports leave it out, and as it is
closed nothing answers in it. The contact's next real message starts a new
conversation, with these in their history.

Rows go straight in through the models (messages are encrypted at rest by
the column type). Nothing runs that a live message would set off: no AI
reply, notification, webhook or email.

Every message keeps its Respond.io id (external_message_id "respondio:<id>"),
which is how running the import again skips what is already here.

A file isn't sorted by contact, so its rows are first copied to a temporary
SQLite file and read back in order: memory stays flat however large it is.
"""

import json
import sqlite3
import tempfile
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.chat_history import ChatHistory
from app.models.session_to_agent import SessionStatus, SessionToAgent
from scripts.respondio_import.attachments import AttachmentStore
from scripts.respondio_import.records import OTHER_CHANNEL, Attachment, MessageRecord
from scripts.respondio_import.report import Tally

EXTERNAL_ID_PREFIX = "respondio:"
# chat_history.attributes key marking an imported message
IMPORTED_KEY = "imported"
SOURCE_NAME = "respondio"
# Fixed, so a conversation's id is the same on every run
SESSION_NAMESPACE = uuid.UUID("8f5d0c64-6c0e-4b8e-9a43-2a4f1d6c3b70")
DEFAULT_GAP = timedelta(hours=24)
# Ids looked up at once when checking what is already imported
LOOKUP_CHUNK = 500

CREATED = "created"
ALREADY = "already imported"


def external_id(message_id: str) -> str:
    return f"{EXTERNAL_ID_PREFIX}{message_id}"


def session_id_for(organization_id: UUID, first_message_id: str) -> UUID:
    return uuid.uuid5(SESSION_NAMESPACE, f"{organization_id}:{first_message_id}")


class _Staging:
    """The file's usable rows, on disk, read back by contact then time."""

    def __init__(self):
        self._file = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self._file.close()
        self.db = sqlite3.connect(self._file.name)
        self.db.execute("CREATE TABLE m (id TEXT PRIMARY KEY, contact TEXT, ts REAL, body TEXT)")

    def add(self, record: MessageRecord) -> bool:
        """False when a row with the same id was already staged."""
        body = asdict(record)
        body["sent_at"] = record.sent_at.isoformat()
        cursor = self.db.execute("INSERT OR IGNORE INTO m VALUES (?, ?, ?, ?)",
                                 (record.message_id, record.contact_id, record.sent_at.timestamp(),
                                  json.dumps(body, ensure_ascii=False)))
        return cursor.rowcount == 1

    def by_contact(self) -> Iterator[List[MessageRecord]]:
        current, batch = None, []
        for contact, body in self.db.execute("SELECT contact, body FROM m ORDER BY contact, ts, id"):
            if contact != current and batch:
                yield batch
                batch = []
            current = contact
            batch.append(_record(json.loads(body)))
        if batch:
            yield batch

    def close(self) -> None:
        self.db.close()
        Path(self._file.name).unlink(missing_ok=True)


def _record(body: dict) -> MessageRecord:
    body["sent_at"] = datetime.fromisoformat(body["sent_at"])
    body["attachments"] = [Attachment(**a) for a in body.get("attachments") or []]
    return MessageRecord(**body)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _later(stored: Optional[datetime], moment: datetime) -> datetime:
    """The later of a stored time (naive from some databases) and moment."""
    return moment if stored is None else max(_aware(stored), moment)


def split_conversations(messages: List[MessageRecord], gap: timedelta) -> List[List[MessageRecord]]:
    """A contact's messages (in time order) cut wherever they went quiet for longer than gap."""
    parts: List[List[MessageRecord]] = []
    for message in messages:
        if parts and message.sent_at - parts[-1][-1].sent_at <= gap:
            parts[-1].append(message)
        else:
            parts.append([message])
    return parts


class MessageImporter:
    def __init__(self, db: Session, organization_id: UUID, customer_by_contact: Dict[str, UUID],
                 tally: Tally, conversations: Tally, files: AttachmentStore,
                 default_channel: Optional[str], gap: timedelta = DEFAULT_GAP):
        self.db = db
        self.organization_id = organization_id
        self.customer_by_contact = customer_by_contact
        self.tally = tally
        self.conversations = conversations
        self.files = files
        self.default_channel = default_channel
        self.gap = gap
        self.imported_at = datetime.now(timezone.utc)

    def import_all(self, records: Iterable[Optional[MessageRecord]], commit_every: int, commit) -> None:
        staging = _Staging()
        try:
            for record in records:
                if record is not None and self._usable(record):
                    if not staging.add(record):
                        self.tally.skip("the same message ID appears twice in the file", record.row)
            staging.db.commit()
            pending = 0
            for messages in staging.by_contact():
                pending += self._import_contact(messages)
                if pending >= commit_every:
                    commit()
                    pending = 0
            commit()
        finally:
            staging.close()

    def _usable(self, record: MessageRecord) -> bool:
        if not record.contact_id:
            self.tally.skip("no contact ID", record.row)
        elif record.contact_id not in self.customer_by_contact:
            self.tally.skip("its contact is not in the contacts file (or was skipped there)", record.row)
        elif record.sent_at is None:
            self.tally.skip("no readable date", record.row)
        elif record.writer is None:
            self.tally.skip(f"sender type not recognised: {record.sender or 'empty'!r}", record.row)
        elif not record.text.strip() and not record.attachments:
            self.tally.skip("no text and no file", record.row)
        else:
            return True
        return False

    def _already_imported(self, messages: List[MessageRecord]) -> Set[str]:
        ids = [external_id(m.message_id) for m in messages]
        found: Set[str] = set()
        for start in range(0, len(ids), LOOKUP_CHUNK):
            rows = self.db.query(ChatHistory.external_message_id).filter(
                ChatHistory.organization_id == self.organization_id,
                ChatHistory.external_message_id.in_(ids[start:start + LOOKUP_CHUNK]),
            ).all()
            found.update(r[0] for r in rows)
        return found

    def _import_contact(self, messages: List[MessageRecord]) -> int:
        """Store a contact's new messages; returns how many."""
        customer_id = self.customer_by_contact[messages[0].contact_id]
        done = self._already_imported(messages)
        written = 0
        for part in split_conversations(messages, self.gap):
            new = [m for m in part if external_id(m.message_id) not in done]
            self.tally.add(ALREADY, len(part) - len(new))
            if not new:
                continue
            session = self._session(part, customer_id)
            for message in new:
                self._store(message, session, customer_id)
                written += 1
        return written

    def _session(self, part: List[MessageRecord], customer_id: UUID) -> SessionToAgent:
        session_id = session_id_for(self.organization_id, part[0].message_id)
        first, last = part[0].sent_at, part[-1].sent_at
        session = self.db.get(SessionToAgent, session_id)
        if session is None:
            session = SessionToAgent(
                session_id=session_id,
                customer_id=customer_id,
                organization_id=self.organization_id,
                channel=next((m.channel for m in part if m.channel), None) or self.default_channel or OTHER_CHANNEL,
                status=SessionStatus.CLOSED,
                imported_at=self.imported_at,
            )
            self.db.add(session)
            self.conversations.add(CREATED)
            # Set after the status, whose change stamped closed_at with the time now
            session.closed_at = last
        else:
            session.closed_at = _later(session.closed_at, last)
        session.assigned_at = first
        session.updated_at = session.closed_at
        self.db.flush()
        return session

    def _store(self, record: MessageRecord, session: SessionToAgent, customer_id: UUID) -> None:
        message = ChatHistory(
            organization_id=self.organization_id,
            customer_id=customer_id,
            session_id=session.session_id,
            message=record.text,
            message_type=record.writer,
            external_message_id=external_id(record.message_id),
            attributes={IMPORTED_KEY: {"from": SOURCE_NAME, "id": record.message_id,
                                       "sender": record.sender}},
            created_at=record.sent_at,
            updated_at=record.sent_at,
        )
        self.db.add(message)
        self.db.flush()
        self.tally.add(CREATED)
        for attachment in record.attachments:
            stored = self.files.add(message, attachment, record.row)
            if not stored:
                # Not lost without a trace: what it was, and where, is kept in the text
                note = f"[{attachment.kind}] {attachment.url}".strip()
                if not (attachment.url and attachment.url in message.message):
                    message.message = "\n".join(p for p in (message.message, note) if p)
