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

One import: contacts first (every message needs its customer), then messages.

Saved in batches, so a large file never sits in one transaction and a run
stopped half way keeps what it saved; running it again carries on, since
nothing already imported is imported twice. A dry run goes through exactly
the same steps and rolls everything back at the end.
"""

from dataclasses import dataclass, field
from datetime import timedelta, timezone, tzinfo
from pathlib import Path
from typing import Callable, Dict, Iterator, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.organization import Organization
from scripts.respondio_import.attachments import AttachmentStore
from scripts.respondio_import.columns import CONTACT_FIELDS, MESSAGE_FIELDS, map_headers
from scripts.respondio_import.contacts import ContactImporter
from scripts.respondio_import.fetch import CONTACTS_FILE, MESSAGES_FILE, channel_sources
from scripts.respondio_import.messages import DEFAULT_GAP, MessageImporter
from scripts.respondio_import.reader import InputError, Row, is_jsonl, read_csv, read_jsonl
from scripts.respondio_import.records import (ContactRecord, contact_from_api, contact_from_csv,
                                              message_from_api, message_from_csv)
from scripts.respondio_import.report import Report, Tally

# Without these a file can't be imported at all
REQUIRED_CONTACT_FIELDS = (("phone", "email", "contact_id"),)
REQUIRED_MESSAGE_FIELDS = (("contact_id",), ("date",), ("content",))
NOT_A_RECORD = "not a readable record"


@dataclass
class ImportOptions:
    organization_id: str
    folder: Optional[Path] = None
    contacts: Optional[Path] = None
    messages: Optional[Path] = None
    channel: Optional[str] = None
    contact_map: Dict[str, str] = field(default_factory=dict)
    message_map: Dict[str, str] = field(default_factory=dict)
    tz: tzinfo = timezone.utc
    day_first: bool = True
    digits_are_international: bool = False
    encoding: Optional[str] = None
    gap: timedelta = DEFAULT_GAP
    batch_size: int = 500
    dry_run: bool = False


def _check_columns(path: Path, mapping: Dict[str, str], required, fields: Dict[str, tuple]) -> None:
    found = set(mapping.values())
    for any_of in required:
        if not found.intersection(any_of):
            names = " or ".join(any_of)
            raise InputError(f"{path.name}: no column for {names}. Name it with --contacts-map/--messages-map "
                             f"\"Header=field\" (fields: {', '.join(fields)})")


def _csv_records(path: Path, options: ImportOptions, fields, required, overrides, report: Report,
                 make: Callable[[Row, Dict[str, str]], object]) -> Iterator:
    headers, encoding, rows = read_csv(path, options.encoding)
    mapping = map_headers(headers, fields, overrides)
    _check_columns(path, mapping, required, fields)
    report.note(f"{path.name}: read as {encoding}; columns used: "
                + ", ".join(f"{h} -> {f}" for h, f in mapping.items()))
    if fields is CONTACT_FIELDS and "phone" not in mapping.values():
        report.note(f"{path.name}: WARNING no phone column found. Contacts can't be matched to their WhatsApp "
                    f"or SMS chats; if there is one, name it with --contacts-map \"Header=phone\"")
    extra = [h for h in headers if h not in mapping]
    if extra:
        report.note(f"{path.name}: other columns: {', '.join(extra)}")
    return (make(row, mapping) for row in rows)


def _jsonl_records(path: Path, tally: Tally, make: Callable[[Row], object]) -> Iterator:
    for row in read_jsonl(path):
        if row.values is None:
            tally.skip(NOT_A_RECORD, row.number)
            yield None
        else:
            yield make(row)


def _contact_records(options: ImportOptions, report: Report, tally: Tally) -> Iterator[Optional[ContactRecord]]:
    if options.folder:
        return _jsonl_records(options.folder / CONTACTS_FILE, tally,
                              lambda row: contact_from_api(row.number, row.values))
    if is_jsonl(options.contacts):
        return _jsonl_records(options.contacts, tally, lambda row: contact_from_api(row.number, row.values))
    return _csv_records(options.contacts, options, CONTACT_FIELDS, REQUIRED_CONTACT_FIELDS, options.contact_map,
                        report, lambda row, mapping: contact_from_csv(row.number, row.values, mapping,
                                                                      options.tz, options.day_first))


def _message_records(options: ImportOptions, report: Report, tally: Tally) -> Optional[Iterator]:
    if options.folder:
        path = options.folder / MESSAGES_FILE
        if not path.is_file():
            return None
        sources = channel_sources(options.folder)
        return _jsonl_records(path, tally, lambda row: message_from_api(row.number, row.values, sources))
    if not options.messages:
        return None
    return _csv_records(options.messages, options, MESSAGE_FIELDS, REQUIRED_MESSAGE_FIELDS, options.message_map,
                        report, lambda row, mapping: message_from_csv(row.number, row.values, mapping,
                                                                      options.channel, options.tz,
                                                                      options.day_first))


def _organization(db: Session, organization_id: str) -> UUID:
    try:
        org_uuid = UUID(str(organization_id))
    except ValueError:
        raise InputError(f"--org-id {organization_id!r} is not an organization id")
    if db.get(Organization, org_uuid) is None:
        raise InputError(f"no organization {org_uuid} in this database")
    return org_uuid


def import_into(db: Session, options: ImportOptions) -> Report:
    """Run the import on an open session. Commits in batches, or for a dry
    run only flushes and rolls back at the end."""
    report = Report(dry_run=options.dry_run)
    org_id = _organization(db, options.organization_id)
    commit = db.flush if options.dry_run else db.commit
    contacts = report.tally("Contacts")
    try:
        importer = ContactImporter(db, org_id, contacts, options.digits_are_international)
        importer.import_all(_contact_records(options, report, contacts), options.batch_size, commit)

        messages = Tally("Messages")
        records = _message_records(options, report, messages)
        if records is not None:
            report.tallies[messages.name] = messages
            # Saved files are named by their path inside the fetched folder
            store = AttachmentStore(db, org_id, options.folder, report.tally("Files"), options.dry_run)
            try:
                MessageImporter(db, org_id, importer.customer_by_contact, messages,
                                report.tally("Conversations"), store, options.channel,
                                options.gap).import_all(records, options.batch_size, commit)
            finally:
                store.close()
        else:
            report.note("No messages file: contacts only.")
    except Exception:
        db.rollback()
        raise
    if options.dry_run:
        db.rollback()
    return report


def run_import(options: ImportOptions) -> Report:
    from app.database import SessionLocal

    for path in (options.contacts, options.messages):
        if path is not None and not Path(path).is_file():
            raise InputError(f"{path}: no such file")
    if options.folder is not None and not (Path(options.folder) / CONTACTS_FILE).is_file():
        raise InputError(f"{options.folder}: no {CONTACTS_FILE} here; is it a folder written by fetch?")
    db = SessionLocal()
    try:
        return import_into(db, options)
    finally:
        db.close()
