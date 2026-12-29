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

Which Respond.io export column holds which field, and how a cell is read.

Respond.io doesn't publish the exact headers of its Data Export files, and a
file opened and saved again in a spreadsheet often comes back with them
respelled. So headers are compared loosely (case, spaces and punctuation
ignored) against a few spellings each, and anything still unknown can be named
on the command line with --map "Header=field".
"""

import re
import unicodedata
from datetime import datetime, timezone, tzinfo
from typing import Dict, Iterable, List, Optional

# field -> the header spellings that mean it, already in their loose form
CONTACT_FIELDS: Dict[str, tuple] = {
    "contact_id": ("contactid", "id", "respondioid", "idcontacto"),
    "first_name": ("firstname", "nombre"),
    "last_name": ("lastname", "apellido", "apellidos"),
    "name": ("name", "fullname", "contactname", "nombrecompleto"),
    "phone": ("phone", "phonenumber", "mobile", "mobilenumber", "telefono", "numerodetelefono", "movil",
              "celular", "whatsapp"),
    "email": ("email", "emailaddress", "correo", "correoelectronico"),
    "country": ("country", "countrycode", "pais"),
    "language": ("language", "idioma"),
    "tags": ("tags", "tag", "etiquetas"),
    "lifecycle": ("lifecycle", "lifecyclestage"),
    "assignee": ("assignee", "assigneeemail", "assignedto"),
    "created_at": ("createdat", "created", "datecreated", "createdon"),
}

MESSAGE_FIELDS: Dict[str, tuple] = {
    "date": ("datetime", "date", "timestamp", "time", "createdat", "sentat"),
    "contact_id": ("contactid",),
    "message_id": ("messageid",),
    "sender_id": ("senderid",),
    "sender_type": ("sendertype", "sender"),
    "traffic": ("traffic", "direction"),
    "message_type": ("messagetype", "contenttype", "type"),
    "content": ("content", "message", "text", "messagecontent", "body"),
    "channel_id": ("channelid",),
}

# Respond.io puts a ' before a cell starting with one of these, so a
# spreadsheet never runs it as a formula ('+60123… for a phone number)
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", ";", "`", "|")

_LOOSE = re.compile(r"[^0-9a-z]")

# Tried in order on a date that isn't ISO 8601 or a unix time. Day first:
# Respond.io shows dates the way most of its users write them.
_DATE_FORMATS_DAY_FIRST = (
    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
    "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y",
    "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y",
    "%b %d, %Y %I:%M %p", "%b %d, %Y %H:%M", "%d %b %Y %H:%M:%S", "%d %b %Y %H:%M", "%d %b %Y",
)
_DATE_FORMATS_MONTH_FIRST = tuple(
    f.replace("%d/%m", "%m/%d").replace("%d-%m", "%m-%d").replace("%d.%m", "%m.%d")
    for f in _DATE_FORMATS_DAY_FIRST
)
# Unix times past this are milliseconds (it is the year 33658 in seconds)
_MILLISECONDS_FROM = 10 ** 12


def loose(header: str) -> str:
    """A header as compared: lower case, letters and digits only, accents
    dropped ("Teléfono" is "telefono")."""
    plain = unicodedata.normalize("NFKD", (header or "").strip().lower())
    return _LOOSE.sub("", plain.encode("ascii", "ignore").decode("ascii"))


def parse_overrides(pairs: Iterable[str], fields: Dict[str, tuple]) -> Dict[str, str]:
    """--map "Header=field" pairs as {loose header: field}; ValueError on a bad one."""
    overrides = {}
    for pair in pairs or ():
        header, sep, field = pair.partition("=")
        field = field.strip()
        if not sep or not header.strip() or field not in fields:
            raise ValueError(f"--map {pair!r}: use \"Header=field\" with field one of {', '.join(fields)}")
        overrides[loose(header)] = field
    return overrides


def map_headers(headers: List[str], fields: Dict[str, tuple],
                overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """{header as written: field} for the headers that name a field. The first
    header to claim a field keeps it; the rest stay extra columns."""
    overrides = overrides or {}
    mapping: Dict[str, str] = {}
    taken = set()
    for header in headers:
        key = loose(header)
        field = overrides.get(key) or next((f for f, names in fields.items() if key in names), None)
        if field and field not in taken:
            mapping[header] = field
            taken.add(field)
    return mapping


def clean_cell(value) -> str:
    """A cell's text without surrounding space or Respond.io's formula guard."""
    text = ("" if value is None else str(value)).strip()
    if len(text) > 1 and text[0] == "'" and text[1] in _FORMULA_STARTS:
        text = text[1:]
    return text


def split_tags(value: str) -> List[str]:
    """Tags as a list, however the file separates them."""
    return [tag.strip() for tag in re.split(r"[,;|]", value or "") if tag.strip()]


def parse_datetime(value, default_tz: tzinfo = timezone.utc, day_first: bool = True) -> Optional[datetime]:
    """An aware datetime from an export cell or API value, or None.

    Takes unix seconds or milliseconds, ISO 8601 and the common spreadsheet
    shapes. A time without a zone is read in default_tz."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _from_unix(value)
    text = clean_cell(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return _from_unix(float(text))
    parsed = _from_iso(text)
    if parsed is None:
        formats = _DATE_FORMATS_DAY_FIRST if day_first else _DATE_FORMATS_MONTH_FIRST
        for fmt in formats:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=default_tz)


def _from_unix(number: float) -> Optional[datetime]:
    if number <= 0:
        return None
    seconds = number / 1000 if number >= _MILLISECONDS_FROM else number
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _from_iso(text: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
