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

scripts.respondio_import: reading Respond.io exports, matching contacts to the
customers channels would find, and importing history once.
"""

import io
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest
from PIL import Image
from sqlalchemy import text

from app.core.config import settings
from app.models.chat_history import ChatHistory
from app.models.customer import Customer
from app.models.file_attachment import FileAttachment
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.repositories.customer import CustomerRepository
from app.utils.phone import normalize_msisdn
from scripts.respondio_import import __main__ as cli
from scripts.respondio_import.columns import (CONTACT_FIELDS, MESSAGE_FIELDS, clean_cell, map_headers,
                                              parse_datetime, parse_overrides, split_tags)
from scripts.respondio_import.contacts import CONTACT_ID_KEY, contact_phone
from scripts.respondio_import.fetch import RespondioClient, fetch
from scripts.respondio_import.reader import LEGACY_ENCODING, UTF8, InputError, read_csv
from scripts.respondio_import.records import message_from_api
from scripts.respondio_import.run import ImportOptions, import_into

CONTACTS_CSV = (
    "Contact ID,First Name,Last Name,Phone Number,Email,Country,Tags,Lifecycle,Pedido favorito\n"
    "101,José,Núñez,'+34612345678,,ES,\"vip, mayorista\",Cliente,Tarta\n"
    "102,María,,,MARIA@Example.com,ES,,,\n"
    "103,Instagram,Only,,,,,,\n"
    ",Nadie,,,,,,,\n"
    "101,José,Again,'+34612345678,,,,,\n"
)

MESSAGES_CSV = (
    "Date & Time,Sender ID,Sender Type,Contact ID,Message ID,Contact Type,Message Type,Content\n"
    "2026-03-01 10:00:00,101,contact,101,m1,contact,text,\"Hola, ¿tenéis tartas?\"\n"
    "2026-03-01 10:05:00,7,user,101,m2,contact,text,\"Sí, de chocolate.\"\n"
    "2026-03-05 09:00:00,101,contact,101,m3,contact,text,Quiero una.\n"
    "2026-03-05 09:01:00,0,workflow,101,m4,contact,text,Gracias por tu pedido\n"
    "2026-03-02 12:00:00,102,contact,102,m5,contact,image,https://cdn.example/photo.jpg\n"
    "2026-03-02 12:00:00,999,contact,999,m6,contact,text,Unknown contact\n"
    "not a date,101,contact,101,m7,contact,text,Bad date\n"
    "2026-03-02 13:00:00,55,mystery,101,m8,contact,text,Who?\n"
    "2026-03-01 10:00:00,101,contact,101,m1,contact,text,\"Hola, ¿tenéis tartas?\"\n"
)


def _write(path, content, encoding="utf-8"):
    path.write_bytes(content.encode(encoding))
    return path


def _options(org, **kwargs):
    return ImportOptions(organization_id=str(org.id), **kwargs)


@pytest.fixture
def files(tmp_path):
    contacts = _write(tmp_path / "contacts.csv", "\ufeff" + CONTACTS_CSV)
    messages = _write(tmp_path / "messages.csv", MESSAGES_CSV)
    return contacts, messages


# --- reading -------------------------------------------------------------

def test_headers_match_loosely_and_overrides_win():
    headers = ["Contact ID", "first_name", "LAST NAME", "Phone number", "Teléfono", "E-mail"]
    mapping = map_headers(headers, CONTACT_FIELDS, parse_overrides(["Teléfono=phone"], CONTACT_FIELDS))
    assert mapping["Contact ID"] == "contact_id"
    assert mapping["first_name"] == "first_name"
    assert mapping["LAST NAME"] == "last_name"
    assert mapping["E-mail"] == "email"
    # The first header to claim a field keeps it
    assert mapping["Phone number"] == "phone" and "Teléfono" not in mapping


def test_spanish_headers_are_known_without_accents_mattering():
    mapping = map_headers(["Nombre", "Apellidos", "Teléfono", "Correo electrónico", "Etiquetas"], CONTACT_FIELDS)
    assert set(mapping.values()) == {"first_name", "last_name", "phone", "email", "tags"}


def test_a_file_without_a_phone_column_is_flagged(db, test_organization, tmp_path):
    path = _write(tmp_path / "c.csv", "Contact ID,Name,Numero raro\n5,Pepe,+34600000000\n")
    report = import_into(db, _options(test_organization, contacts=path, dry_run=True))
    assert "WARNING no phone column" in report.render()
    # Nothing about messages or files when there were none
    assert "Messages" not in report.render() and "Files" not in report.render()


def test_bad_override_is_refused():
    with pytest.raises(ValueError):
        parse_overrides(["Phone"], CONTACT_FIELDS)
    with pytest.raises(ValueError):
        parse_overrides(["Phone=telephone"], CONTACT_FIELDS)


def test_cells_lose_the_formula_guard_and_tags_split():
    assert clean_cell("'+60123456789 ") == "+60123456789"
    assert clean_cell("'quoted") == "'quoted"
    assert split_tags("vip; mayorista|nuevo, ") == ["vip", "mayorista", "nuevo"]


@pytest.mark.parametrize("value, expected", [
    ("2026-03-01T10:00:00Z", datetime(2026, 3, 1, 10, tzinfo=timezone.utc)),
    ("1772359200", datetime(2026, 3, 1, 10, tzinfo=timezone.utc)),
    ("1772359200000", datetime(2026, 3, 1, 10, tzinfo=timezone.utc)),
    ("01/03/2026 10:00", datetime(2026, 3, 1, 10, tzinfo=timezone.utc)),
    ("nonsense", None),
    ("", None),
])
def test_dates(value, expected):
    assert parse_datetime(value) == expected


def test_dates_month_first_and_in_a_zone():
    madrid = ZoneInfo("Europe/Madrid")
    assert parse_datetime("03/01/2026 10:00", madrid, day_first=False) == datetime(2026, 3, 1, 10, tzinfo=madrid)


def test_reads_utf8_with_bom(tmp_path):
    path = _write(tmp_path / "c.csv", "\ufeffName,Phone\nJosé,+34600000000\n")
    headers, encoding, rows = read_csv(path)
    assert headers == ["Name", "Phone"] and encoding == UTF8
    assert [r.values["Name"] for r in rows] == ["José"]


def test_reads_a_spreadsheet_saved_csv(tmp_path):
    # Excel in a Spanish locale: Windows-1252 and ';'
    path = _write(tmp_path / "c.csv", "Nombre;Teléfono\nJosé Núñez;+34600000000\n", LEGACY_ENCODING)
    headers, encoding, rows = read_csv(path)
    assert encoding == LEGACY_ENCODING and headers == ["Nombre", "Teléfono"]
    row = next(rows)
    assert row.values["Nombre"] == "José Núñez" and row.number == 2


def test_empty_file_and_duplicate_headers_are_refused(tmp_path):
    with pytest.raises(InputError):
        read_csv(_write(tmp_path / "e.csv", ""))
    with pytest.raises(InputError):
        read_csv(_write(tmp_path / "d.csv", "Phone,Phone\n1,2\n"))


def test_import_without_an_identity_column_is_refused(db, test_organization, tmp_path):
    path = _write(tmp_path / "c.csv", "Nombre\nJosé\n")
    with pytest.raises(InputError, match="phone or email or contact_id"):
        import_into(db, _options(test_organization, contacts=path))


# --- contacts ------------------------------------------------------------

def test_contacts_become_customers_keyed_like_the_channels(db, test_organization, files):
    contacts, _ = files
    report = import_into(db, _options(test_organization, contacts=contacts))
    tally = report.tallies["Contacts"]
    assert tally.counts["created"] == 3
    assert tally.skipped["no phone, email or contact ID to know them by"] == 1
    assert tally.skipped["the same contact ID appears twice in the file"] == 1

    jose = db.query(Customer).filter(Customer.phone == "+34612345678").one()
    assert jose.full_name == "José Núñez"
    # The address a WhatsApp message from this number would have made
    assert jose.email == "34612345678@whatsapp.channel"
    assert jose.meta_data[CONTACT_ID_KEY] == "101"
    assert jose.meta_data["Tags"] == "vip, mayorista"
    assert jose.meta_data["Pedido favorito"] == "Tarta"

    maria = db.query(Customer).filter(Customer.full_name == "María").one()
    assert maria.email == "maria@example.com" and maria.phone is None
    only_id = db.query(Customer).filter(Customer.full_name == "Instagram Only").one()
    assert only_id.email == "respondio-103@noemail.com"


def test_their_next_whatsapp_message_finds_the_imported_customer(db, test_organization, files):
    contacts, _ = files
    import_into(db, _options(test_organization, contacts=contacts))
    imported = db.query(Customer).filter(Customer.phone == "+34612345678").one()
    # What app/services/channel_chat.py does for an inbound WhatsApp message
    wa_id = "34612345678"
    found = CustomerRepository(db).get_or_create_customer(
        email=f"{wa_id}@whatsapp.channel", organization_id=test_organization.id,
        full_name="Whatsapp user 34612345", phone=normalize_msisdn(wa_id))
    assert found.id == imported.id
    assert db.query(Customer).count() == 3


def test_an_existing_customer_is_matched_and_only_filled_in(db, test_organization, files):
    contacts, _ = files
    # Already wrote in on WhatsApp before the import, under a placeholder name
    existing = CustomerRepository(db).get_or_create_customer(
        email="34612345678@whatsapp.channel", organization_id=test_organization.id,
        full_name="Whatsapp user 34612345", phone="+34612345678")
    # And an email-channel customer, in other case
    db.add(Customer(email="maria@example.com", full_name="Maria R", organization_id=test_organization.id))
    db.commit()

    report = import_into(db, _options(test_organization, contacts=contacts))
    assert report.tallies["Contacts"].counts["matched"] == 2
    assert report.tallies["Contacts"].counts["created"] == 1
    db.refresh(existing)
    assert existing.full_name == "José Núñez"
    assert existing.meta_data[CONTACT_ID_KEY] == "101"
    # A real name a teammate gave is kept
    assert db.query(Customer).filter(Customer.email == "maria@example.com").one().full_name == "Maria R"


def test_a_number_that_isnt_one_is_kept_in_details(db, test_organization, tmp_path):
    path = _write(tmp_path / "c.csv", "Contact ID,Name,Phone Number\n5,Pepe,0612 345\n")
    import_into(db, _options(test_organization, contacts=path))
    pepe = db.query(Customer).one()
    assert pepe.phone is None and pepe.email == "respondio-5@noemail.com"
    assert pepe.meta_data["Phone (as exported)"] == "0612 345"


def test_bare_digits_are_not_taken_for_an_international_number():
    assert contact_phone("+34 612 345 678") == "+34612345678"
    assert contact_phone("0034612345678") == "+34612345678"
    # National: as '+612345678' it would be someone in Australia
    assert contact_phone("612345678") is None
    assert contact_phone("34612345678", digits_are_international=True) == "+34612345678"


def test_email_matches_in_any_case_and_never_a_merged_row(db, test_organization, tmp_path):
    survivor = Customer(email="otra@example.com", organization_id=test_organization.id)
    db.add(survivor)
    db.flush()
    db.add(Customer(email="respondio-9@noemail.com", organization_id=test_organization.id,
                    merged_into_customer_id=survivor.id))
    mixed = Customer(email="Maria@Tienda.es", full_name="Maria", organization_id=test_organization.id)
    db.add(mixed)
    db.commit()
    path = _write(tmp_path / "c.csv", "Contact ID,Name,Email\n8,María,maria@tienda.es\n9,Pepe,\n")
    report = import_into(db, _options(test_organization, contacts=path))
    assert report.tallies["Contacts"].counts["matched"] == 2
    assert db.query(Customer).filter(Customer.email.ilike("maria@tienda.es")).count() == 1
    db.refresh(mixed)
    assert mixed.meta_data[CONTACT_ID_KEY] == "8"
    # Pepe's stand-in is held by a merged-away row: he is the customer it became
    db.refresh(survivor)
    assert survivor.meta_data[CONTACT_ID_KEY] == "9"


# --- messages ------------------------------------------------------------

def test_history_becomes_closed_imported_conversations(db, test_organization, files):
    contacts, messages = files
    report = import_into(db, _options(test_organization, contacts=contacts, messages=messages,
                                      channel="whatsapp"))
    tally = report.tallies["Messages"]
    assert tally.counts["created"] == 5
    assert tally.skipped["its contact is not in the contacts file (or was skipped there)"] == 1
    assert tally.skipped["no readable date"] == 1
    assert tally.skipped["sender type not recognised: 'mystery'"] == 1
    assert tally.skipped["the same message ID appears twice in the file"] == 1

    jose = db.query(Customer).filter(Customer.phone == "+34612345678").one()
    sessions = db.query(SessionToAgent).filter(SessionToAgent.customer_id == jose.id) \
        .order_by(SessionToAgent.assigned_at).all()
    # 1 and 5 March: four days apart, two conversations
    assert len(sessions) == 2
    for session in sessions:
        assert session.status == SessionStatus.CLOSED
        assert session.imported_at is not None
        assert session.channel == "whatsapp"
        assert session.agent_id is None
    assert sessions[0].closed_at.replace(tzinfo=None) == datetime(2026, 3, 1, 10, 5)

    rows = db.query(ChatHistory).filter(ChatHistory.session_id == sessions[0].session_id) \
        .order_by(ChatHistory.created_at).all()
    assert [(r.message_type, r.message) for r in rows] == [
        ("user", "Hola, ¿tenéis tartas?"), ("agent", "Sí, de chocolate.")]
    assert rows[0].created_at.replace(tzinfo=None) == datetime(2026, 3, 1, 10, 0)
    assert rows[0].external_message_id == "respondio:m1"
    assert rows[0].attributes["imported"]["from"] == "respondio"
    later = db.query(ChatHistory).filter(ChatHistory.session_id == sessions[1].session_id).all()
    assert {r.message_type for r in later} == {"user", "bot"}

    # Encrypted at rest, like every message
    stored = db.execute(text("SELECT message FROM chat_history WHERE external_message_id = 'respondio:m1'")).scalar()
    assert stored != "Hola, ¿tenéis tartas?"

    # A file the CSV only links stays as its link
    photo = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:m5").one()
    assert photo.message == "https://cdn.example/photo.jpg"
    assert report.tallies["Files"].skipped["not downloaded (only the API fetch downloads files)"] == 1


def test_running_it_again_imports_nothing_twice(db, test_organization, files):
    contacts, messages = files
    options = _options(test_organization, contacts=contacts, messages=messages, channel="whatsapp")
    import_into(db, options)
    counts = (db.query(Customer).count(), db.query(SessionToAgent).count(), db.query(ChatHistory).count())

    again = import_into(db, options)
    assert (db.query(Customer).count(), db.query(SessionToAgent).count(), db.query(ChatHistory).count()) == counts
    assert again.tallies["Contacts"].counts["matched"] == 3
    assert again.tallies["Contacts"].counts["created"] == 0
    assert again.tallies["Messages"].counts["created"] == 0
    assert again.tallies["Messages"].counts["already imported"] == 5
    assert again.tallies["Conversations"].counts["created"] == 0


def test_a_later_export_adds_only_the_new_messages(db, test_organization, files, tmp_path):
    contacts, messages = files
    import_into(db, _options(test_organization, contacts=contacts, messages=messages, channel="whatsapp"))
    newer = _write(tmp_path / "newer.csv", MESSAGES_CSV + "2026-03-05 09:30:00,101,contact,101,m9,contact,text,Para el sábado\n")
    report = import_into(db, _options(test_organization, contacts=contacts, messages=newer, channel="whatsapp"))
    assert report.tallies["Messages"].counts["created"] == 1
    added = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:m9").one()
    earlier = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:m3").one()
    # Same quiet stretch: the same conversation, now ending later
    assert added.session_id == earlier.session_id
    session = db.get(SessionToAgent, added.session_id)
    assert session.closed_at.replace(tzinfo=None) == datetime(2026, 3, 5, 9, 30)


def test_dry_run_saves_nothing_and_counts_the_same(db, test_organization, files):
    contacts, messages = files
    options = _options(test_organization, contacts=contacts, messages=messages, channel="whatsapp", dry_run=True)
    report = import_into(db, options)
    assert db.query(Customer).count() == 0
    assert db.query(ChatHistory).count() == 0
    assert db.query(SessionToAgent).count() == 0
    assert report.tallies["Contacts"].counts["created"] == 3
    assert report.tallies["Messages"].counts["created"] == 5
    assert report.render().startswith("DRY RUN")


def test_unknown_organization_is_refused(db, test_organization, files):
    contacts, _ = files
    with pytest.raises(InputError, match="no organization"):
        import_into(db, ImportOptions(organization_id="00000000-0000-0000-0000-000000000001", contacts=contacts))
    with pytest.raises(InputError, match="not an organization id"):
        import_into(db, ImportOptions(organization_id="acme", contacts=contacts))


# --- the API folder ------------------------------------------------------

def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
    return buffer.getvalue()


def _api_folder(tmp_path):
    folder = tmp_path / "respondio"
    (folder / "files").mkdir(parents=True)
    (folder / "files" / "900-0.png").write_bytes(_png())
    (folder / "channels.json").write_text(json.dumps([{"id": 55, "source": "facebook"}]))
    contact = {"id": 7, "firstName": "Lucía", "lastName": "Gómez", "phone": None, "email": None,
               "countryCode": "AR", "tags": ["nuevo"], "custom_fields": [{"name": "Ciudad", "value": "Rosario"}],
               "channels": [{"id": 55, "source": "facebook"}]}
    messages = [
        {"messageId": 900, "contactId": 7, "channelId": 55, "traffic": "incoming",
         "message": {"type": "attachment", "attachment": {"type": "image", "url": "https://x/a.png"}},
         "status": [{"value": "delivered", "timestamp": 1772359200}],
         "files": [{"kind": "image", "url": "https://x/a.png", "path": "files/900-0.png",
                    "content_type": "image/png"}]},
        {"messageId": 901, "contactId": 7, "channelId": 55, "traffic": "outgoing",
         "message": {"type": "text", "text": "¡Qué bonita!"}, "sender": {"source": "user"},
         "status": [{"value": "sent", "timestamp": 1772359260}]},
        {"messageId": 902, "contactId": 7, "channelId": 55, "traffic": "outgoing",
         "message": {"type": "attachment", "attachment": {"type": "file", "url": "https://x/b.pdf"}},
         "sender": {"source": "user"}, "status": [{"value": "sent", "timestamp": 1772359270}],
         "files": [{"kind": "file", "url": "https://x/b.pdf", "path": "../../etc/passwd"}]},
    ]
    (folder / "contacts.jsonl").write_text(json.dumps(contact) + "\nnot json\n", encoding="utf-8")
    (folder / "messages.jsonl").write_text("\n".join(json.dumps(m) for m in messages) + "\n", encoding="utf-8")
    return folder


def test_a_fetched_folder_imports_with_its_files(db, test_organization, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "S3_FILE_STORAGE", False)
    folder = _api_folder(tmp_path)
    report = import_into(db, _options(test_organization, folder=folder))

    assert report.tallies["Contacts"].skipped["not a readable record"] == 1
    lucia = db.query(Customer).one()
    assert lucia.full_name == "Lucía Gómez" and lucia.email == "respondio-7@noemail.com"
    assert lucia.meta_data["Ciudad"] == "Rosario"
    assert lucia.meta_data["Respond.io channels"] == "messenger"

    session = db.query(SessionToAgent).one()
    assert session.channel == "messenger"
    photo = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:900").one()
    attachment = db.query(FileAttachment).one()
    assert attachment.chat_history_id == photo.id and attachment.content_type == "image/png"
    assert attachment.uploaded_by_customer_id == lucia.id
    assert (tmp_path / "uploads").exists()
    # A path pointing outside the files folder is never read
    pdf = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:902").one()
    assert pdf.message == "[file] https://x/b.pdf"
    assert report.tallies["Files"].counts["stored"] == 1


def test_a_dry_run_stores_no_file(db, test_organization, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "S3_FILE_STORAGE", False)
    report = import_into(db, _options(test_organization, folder=_api_folder(tmp_path), dry_run=True))
    assert report.tallies["Files"].counts["would be stored"] == 1
    assert not (tmp_path / "uploads").exists()
    assert db.query(FileAttachment).count() == 0


def test_a_folder_fetched_without_files_keeps_their_links(db, test_organization, tmp_path):
    folder = _api_folder(tmp_path)
    lines = [json.loads(line) for line in (folder / "messages.jsonl").read_text().splitlines()]
    for line in lines:
        line.pop("files", None)
    (folder / "messages.jsonl").write_text("\n".join(json.dumps(m) for m in lines))
    (folder / "channels.json").unlink()
    import_into(db, _options(test_organization, folder=folder))
    photo = db.query(ChatHistory).filter(ChatHistory.external_message_id == "respondio:900").one()
    assert photo.message == "[image] https://x/a.png"
    # No channel list: not taken for a widget chat
    assert db.query(SessionToAgent).one().channel == "api"


def test_api_message_time_is_its_first_status():
    message = message_from_api(1, {"messageId": 1, "contactId": 2, "traffic": "outgoing",
                                   "sender": {"source": "workflow"}, "message": {"type": "text", "text": "hi"},
                                   "status": [{"value": "read", "timestamp": 1772359300},
                                              {"value": "sent", "timestamp": 1772359200}]}, {})
    assert message.sent_at == datetime(2026, 3, 1, 10, tzinfo=timezone.utc)
    assert message.writer == "bot" and message.channel is None


# --- fetch ---------------------------------------------------------------

def test_fetch_pages_waits_when_told_and_downloads_files(tmp_path):
    calls = {"list": 0}
    png = _png()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/space/channel"):
            return httpx.Response(200, json={"items": [{"id": 1, "source": "whatsapp"}], "pagination": {}})
        if path.endswith("/contact/list"):
            calls["list"] += 1
            if calls["list"] == 1:
                return httpx.Response(429, headers={"Retry-After": "1"})
            if "cursorId" not in str(request.url):
                return httpx.Response(200, json={"items": [{"id": 1, "firstName": "A"}],
                                                 "pagination": {"next": "https://api.respond.io/v2/contact/list?limit=100&cursorId=1"}})
            return httpx.Response(200, json={"items": [{"id": 2, "firstName": "B"}], "pagination": {"next": None}})
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": 1, "source": "whatsapp"}]})
        if path.endswith("/message/list"):
            if "id:1" in path:
                return httpx.Response(200, json={"items": [{"messageId": 10, "traffic": "incoming", "message": {
                    "type": "attachment", "attachment": {"type": "image", "url": "https://files.example/media/abc123?sig=1"}}}]})
            return httpx.Response(200, json={"items": []})
        if request.url.host == "files.example":
            # A media link with no extension: named from its type
            return httpx.Response(200, content=png, headers={"content-type": "image/png"})
        return httpx.Response(404)

    slept = []
    client = RespondioClient("t", http=httpx.Client(transport=httpx.MockTransport(handler)), sleep=slept.append)
    counts = fetch(client, tmp_path / "out", say=lambda _: None)
    assert counts["contacts"] == 2 and counts["messages"] == 1 and counts["files"] == 1
    assert 1.0 in slept
    saved = [json.loads(line) for line in (tmp_path / "out" / "messages.jsonl").read_text().splitlines()]
    assert saved[0]["contactId"] == 1
    assert saved[0]["files"][0]["path"] == "files/10-0.png"
    assert (tmp_path / "out" / "files" / "10-0.png").read_bytes() == png


def test_fetch_stops_on_a_refused_token(tmp_path):
    client = RespondioClient("bad", http=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(401))), sleep=lambda _: None)
    with pytest.raises(Exception, match="refused the token"):
        fetch(client, tmp_path / "out", say=lambda _: None)


# --- command line --------------------------------------------------------

@pytest.mark.parametrize("argv, message", [
    (["import", "--org-id", "x"], "give --folder"),
    (["import", "--org-id", "x", "--contacts", "c.csv", "--messages", "m.csv"], "needs --channel"),
    (["import", "--org-id", "x", "--contacts", "c.csv", "--timezone", "Mars/Base"], "time zone"),
    (["import", "--org-id", "x", "--contacts", "c.csv", "--contacts-map", "Tel"], "Header=field"),
])
def test_command_line_refuses_bad_options(argv, message, capsys):
    assert cli.main(argv) == 2
    assert message in capsys.readouterr().err
