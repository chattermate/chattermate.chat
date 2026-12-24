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

A Respond.io contact or message, whichever file it came from.

The two sources are the Data Export CSVs (Workspace settings > Data export)
and the records the fetch step saved from the Respond.io API. Both become the
same records here, so importing never needs to know which it was given.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from typing import Dict, List, Optional

from scripts.respondio_import.columns import clean_cell, parse_datetime, split_tags

# Who wrote a message, as ChatterMate stores it (chat_history.message_type)
CUSTOMER = "user"
TEAM = "agent"
AUTOMATION = "bot"

# Respond.io channel sources (the API's ContactChannel.source) -> ChatterMate
# channel (app.models.channels.ChannelType values)
CHANNEL_BY_SOURCE = {
    "whatsapp": "whatsapp", "whatsapp_cloud": "whatsapp", "360dialog_whatsapp": "whatsapp",
    "twilio_whatsapp": "whatsapp", "message_bird_whatsapp": "whatsapp", "nexmo_whatsapp": "whatsapp",
    "facebook": "messenger", "instagram": "instagram", "telegram": "telegram", "line": "line",
    "gmail": "email", "other_email": "email",
    "twillio": "sms", "message_bird": "sms", "nexmo": "sms",
}
# Viber, WeChat, X, custom channels: no ChatterMate channel of their own
OTHER_CHANNEL = "api"

# The API's message.sender.source -> who wrote it. 'echo' is a reply typed
# in the channel's own app (WhatsApp Business on the phone): a person.
_API_SENDERS = {"user": TEAM, "echo": TEAM, "ai_agent": AUTOMATION, "workflow": AUTOMATION,
                "broadcast": AUTOMATION, "api": AUTOMATION}
# Words in a CSV "Sender Type" cell, checked in this order
_CSV_SENDER_WORDS = (
    (("contact", "customer", "incoming", "visitor"), CUSTOMER),
    (("ai", "bot", "workflow", "broadcast", "automation", "api", "system"), AUTOMATION),
    (("user", "agent", "human", "echo", "member"), TEAM),
)


@dataclass
class ContactRecord:
    row: int
    contact_id: str = ""
    full_name: str = ""
    phone: str = ""
    email: str = ""
    created_at: Optional[datetime] = None
    # Everything else worth keeping, shown to the team beside the chat
    details: Dict[str, str] = field(default_factory=dict)
    # ChatterMate channels this contact used on Respond.io, when known
    channels: List[str] = field(default_factory=list)


@dataclass
class Attachment:
    kind: str                    # image, video, audio, file
    url: str = ""
    path: str = ""               # saved by the fetch step, relative to its folder
    content_type: str = ""
    filename: str = ""


@dataclass
class MessageRecord:
    row: int
    message_id: str
    contact_id: str
    sent_at: Optional[datetime]
    writer: Optional[str]        # CUSTOMER, TEAM, AUTOMATION; None = not known
    text: str = ""
    channel: Optional[str] = None
    sender: str = ""             # as Respond.io named it, for the record
    attachments: List[Attachment] = field(default_factory=list)


def _full_name(first: str, last: str, name: str) -> str:
    joined = " ".join(p for p in (first, last) if p)
    return joined or name


def contact_from_csv(number: int, values: Dict[str, str], mapping: Dict[str, str],
                     tz: tzinfo = timezone.utc, day_first: bool = True) -> ContactRecord:
    fields = {f: clean_cell(values.get(h)) for h, f in mapping.items()}
    details = {h: clean_cell(v) for h, v in values.items() if h not in mapping and clean_cell(v)}
    for key in ("country", "language", "lifecycle", "assignee"):
        if fields.get(key):
            details[key.capitalize()] = fields[key]
    if fields.get("tags"):
        details["Tags"] = ", ".join(split_tags(fields["tags"]))
    return ContactRecord(
        row=number,
        contact_id=fields.get("contact_id", ""),
        full_name=_full_name(fields.get("first_name", ""), fields.get("last_name", ""), fields.get("name", "")),
        phone=fields.get("phone", ""),
        email=fields.get("email", ""),
        created_at=parse_datetime(fields.get("created_at"), tz, day_first),
        details=details,
    )


def contact_from_api(number: int, record: dict) -> ContactRecord:
    """A contact as the fetch step saved it: the API's Contact plus "channels"."""
    details = {}
    if record.get("countryCode"):
        details["Country"] = str(record["countryCode"])
    if record.get("language"):
        details["Language"] = str(record["language"])
    if record.get("lifecycle"):
        details["Lifecycle"] = str(record["lifecycle"])
    if record.get("tags"):
        details["Tags"] = ", ".join(str(t) for t in record["tags"] if t)
    assignee = record.get("assignee") or {}
    if isinstance(assignee, dict) and assignee.get("email"):
        details["Assignee"] = str(assignee["email"])
    for custom in record.get("custom_fields") or []:
        if isinstance(custom, dict) and custom.get("name") and custom.get("value") not in (None, ""):
            details[str(custom["name"])] = str(custom["value"])
    channels = []
    for channel in record.get("channels") or []:
        source = channel.get("source") if isinstance(channel, dict) else None
        mapped = CHANNEL_BY_SOURCE.get(source, OTHER_CHANNEL) if source else None
        if mapped and mapped not in channels:
            channels.append(mapped)
    return ContactRecord(
        row=number,
        contact_id=clean_cell(record.get("id")),
        full_name=_full_name(clean_cell(record.get("firstName")), clean_cell(record.get("lastName")), ""),
        phone=clean_cell(record.get("phone")),
        email=clean_cell(record.get("email")),
        created_at=parse_datetime(record.get("created_at")),
        details=details,
        channels=channels,
    )


def _csv_writer(sender_type: str, traffic: str, sender_id: str, contact_id: str) -> Optional[str]:
    traffic = traffic.lower()
    if traffic == "incoming":
        return CUSTOMER
    words = sender_type.lower().replace("_", " ").split()
    for keys, writer in _CSV_SENDER_WORDS:
        if any(k in words for k in keys):
            return writer
    if sender_id and sender_id == contact_id:
        return CUSTOMER
    return TEAM if traffic == "outgoing" else None


def stand_in_id(contact_id: str, sent_at: Optional[datetime], text: str) -> str:
    """An id for a message the file gave none, the same on every run."""
    seed = f"{contact_id}|{sent_at.isoformat() if sent_at else ''}|{text}"
    return "h" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def message_from_csv(number: int, values: Dict[str, str], mapping: Dict[str, str], channel: Optional[str],
                     tz: tzinfo = timezone.utc, day_first: bool = True) -> MessageRecord:
    fields = {f: clean_cell(values.get(h)) for h, f in mapping.items()}
    contact_id = fields.get("contact_id", "")
    sent_at = parse_datetime(fields.get("date"), tz, day_first)
    text = fields.get("content", "")
    kind = fields.get("message_type", "").lower()
    attachments = []
    # The CSV names a file but carries none: its text (often a link) is kept
    if kind in ("image", "video", "audio", "file", "attachment") and text.startswith(("http://", "https://")):
        attachments.append(Attachment(kind=kind, url=text))
    return MessageRecord(
        row=number,
        message_id=fields.get("message_id") or stand_in_id(contact_id, sent_at, text),
        contact_id=contact_id,
        sent_at=sent_at,
        writer=_csv_writer(fields.get("sender_type", ""), fields.get("traffic", ""),
                           fields.get("sender_id", ""), contact_id),
        text=text,
        channel=channel,
        sender=fields.get("sender_type", ""),
        attachments=attachments,
    )


def _api_sent_at(record: dict) -> Optional[datetime]:
    """The API's message has no time of its own: the first status's is when it was sent."""
    times = [s.get("timestamp") for s in record.get("status") or [] if isinstance(s, dict)]
    parsed = [t for t in (parse_datetime(v) for v in times) if t is not None]
    return min(parsed) if parsed else parse_datetime(record.get("timestamp"))


def _api_writer(record: dict) -> Optional[str]:
    if record.get("traffic") == "incoming":
        return CUSTOMER
    source = (record.get("sender") or {}).get("source")
    if source in _API_SENDERS:
        return _API_SENDERS[source]
    return TEAM if record.get("traffic") == "outgoing" else None


def _api_text(body: dict) -> str:
    kind = body.get("type")
    if kind == "text":
        return str(body.get("text") or "")
    if kind == "email":
        subject, text = body.get("subject"), body.get("text")
        return "\n\n".join(str(p) for p in (subject, text) if p)
    if kind == "whatsapp_template":
        template = body.get("template") or {}
        return f"[WhatsApp template: {template.get('name') or 'unnamed'}]"
    if kind == "quick_reply":
        return str(body.get("text") or body.get("title") or "")
    return ""


def message_attachments(body: dict) -> List[dict]:
    """The attachments of an API message body: one on an attachment message,
    any number on an email."""
    found = []
    if body.get("type") == "attachment" and isinstance(body.get("attachment"), dict):
        found.append(body["attachment"])
    found.extend(a for a in body.get("attachments") or [] if isinstance(a, dict))
    return found


def message_from_api(number: int, record: dict, channel_sources: Dict[str, str]) -> MessageRecord:
    """A message as the fetch step saved it: the API's Message plus "files",
    the attachments it downloaded."""
    body = record.get("message") if isinstance(record.get("message"), dict) else {}
    files = record.get("files")
    if files is None:
        # Fetched without its files: still say what was sent, and where
        files = [{"kind": a.get("type"), "url": a.get("url"), "filename": a.get("fileName")}
                 for a in message_attachments(body)]
    attachments = [Attachment(kind=str(f.get("kind") or "file"), url=str(f.get("url") or ""),
                              path=str(f.get("path") or ""), content_type=str(f.get("content_type") or ""),
                              filename=str(f.get("filename") or ""))
                   for f in files if isinstance(f, dict)]
    source = channel_sources.get(str(record.get("channelId")))
    return MessageRecord(
        row=number,
        message_id=clean_cell(record.get("messageId")),
        contact_id=clean_cell(record.get("contactId")),
        sent_at=_api_sent_at(record),
        writer=_api_writer(record),
        text=_api_text(body),
        channel=CHANNEL_BY_SOURCE.get(source, OTHER_CHANNEL) if source else None,
        sender=str((record.get("sender") or {}).get("source") or record.get("traffic") or ""),
        attachments=attachments,
    )
