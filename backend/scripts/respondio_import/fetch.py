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

Download a Respond.io workspace through its API (v2) into a folder, for the
import step to read: contacts.jsonl, messages.jsonl, channels.json and the
messages' files under files/.

This is the way to bring the files across: the Data Export CSVs don't carry
them. Files are downloaded now because a link from the API may not last.

Needs an API access token (Respond.io: Settings > Integrations > Developer
API). Nothing is written to ChatterMate here, and nothing is changed on
Respond.io: every call reads.

Respond.io allows 5 requests a second per path, so this paces itself and
waits when told to (429, or 449 "queued").
"""

import json
import mimetypes
import time
from pathlib import Path
from typing import Callable, Dict, Iterator, Optional
from urllib.parse import urlparse

import httpx

from app.services.file_upload_service import MAX_FILE_SIZE
from scripts.respondio_import.records import message_attachments

API_BASE = "https://api.respond.io/v2"
CONTACT_PAGE = 100   # the API's maximum
MESSAGE_PAGE = 50    # the API's maximum for messages
CHANNEL_PAGE = 100
MIN_INTERVAL = 0.25  # seconds between calls: under 5 a second
RETRIES = 6
DEFAULT_RETRY_AFTER = 2.0
TIMEOUT = 60.0
WAIT_STATUSES = (429, 449, 502, 503, 504)

CONTACTS_FILE = "contacts.jsonl"
MESSAGES_FILE = "messages.jsonl"
CHANNELS_FILE = "channels.json"
FILES_DIR = "files"


class FetchError(RuntimeError):
    pass


class RespondioClient:
    def __init__(self, token: str, base: str = API_BASE, http: Optional[httpx.Client] = None,
                 sleep: Callable[[float], None] = time.sleep):
        if not token:
            raise FetchError("an API access token is needed")
        self.base = base.rstrip("/")
        self.http = http or httpx.Client(timeout=TIMEOUT)
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.sleep = sleep
        self._last = 0.0

    def request(self, method: str, path_or_url: str, **kwargs) -> dict:
        url = path_or_url if path_or_url.startswith("http") else f"{self.base}{path_or_url}"
        for _ in range(RETRIES):
            wait = MIN_INTERVAL - (time.monotonic() - self._last)
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()
            response = self.http.request(method, url, headers=self.headers, **kwargs)
            if response.status_code in WAIT_STATUSES:
                self.sleep(_retry_after(response))
                continue
            if response.status_code == 401:
                raise FetchError("Respond.io refused the token (401): check it and its workspace")
            if response.status_code >= 400:
                raise FetchError(f"{method} {url}: HTTP {response.status_code} {response.text[:200]}")
            return response.json()
        raise FetchError(f"{method} {url}: still rate limited after {RETRIES} tries")

    def pages(self, method: str, path: str, **kwargs) -> Iterator[dict]:
        """Every item of a paged list, following pagination.next."""
        url = path
        while url:
            body = self.request(method, url, **kwargs)
            yield from body.get("items") or []
            url = (body.get("pagination") or {}).get("next")

    def channels(self) -> Iterator[dict]:
        return self.pages("GET", f"/space/channel?limit={CHANNEL_PAGE}")

    def contacts(self) -> Iterator[dict]:
        return self.pages("POST", f"/contact/list?limit={CONTACT_PAGE}",
                          json={"search": "", "filter": {"$and": []}, "timezone": "UTC"})

    def contact_channels(self, contact_id) -> Iterator[dict]:
        return self.pages("GET", f"/contact/id:{contact_id}/channels?limit={CHANNEL_PAGE}")

    def messages(self, contact_id) -> Iterator[dict]:
        return self.pages("GET", f"/contact/id:{contact_id}/message/list?limit={MESSAGE_PAGE}")

    def download(self, url: str, target: Path) -> Optional[str]:
        """Save a file, up to the size an upload may be; its content type, or
        None when it couldn't be fetched or is too big."""
        if urlparse(url).scheme != "https":
            return None
        try:
            with self.http.stream("GET", url, follow_redirects=True) as response:
                if response.status_code != 200:
                    return None
                size = 0
                with open(target, "wb") as f:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_FILE_SIZE:
                            break
                        f.write(chunk)
                if size > MAX_FILE_SIZE:
                    target.unlink(missing_ok=True)
                    return None
                return response.headers.get("content-type", "").split(";")[0].strip()
        except httpx.HTTPError:
            target.unlink(missing_ok=True)
            return None


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(float(response.headers.get("Retry-After", DEFAULT_RETRY_AFTER)), MIN_INTERVAL)
    except ValueError:
        return DEFAULT_RETRY_AFTER


def _file_name(message_id, index: int, url: str, content_type: Optional[str]) -> str:
    # The type the server sent outranks the link's own suffix
    extension = mimetypes.guess_extension(content_type or "") or Path(urlparse(url).path).suffix.lower()
    if len(extension) > 6:
        extension = ""
    return f"{message_id}-{index}{extension}"


def _with_files(client: RespondioClient, message: dict, files_dir: Path) -> dict:
    """The message, with "files": each attachment it has, and where it was saved."""
    body = message.get("message") if isinstance(message.get("message"), dict) else {}
    files = []
    for index, attachment in enumerate(message_attachments(body)):
        url = str(attachment.get("url") or "")
        entry = {"kind": attachment.get("type") or "file", "url": url,
                 "filename": attachment.get("fileName") or ""}
        if url:
            download = files_dir / f"{message.get('messageId')}-{index}.part"
            content_type = client.download(url, download)
            if content_type is not None:
                # Named once its type is known: a media link often has no extension
                target = download.with_name(_file_name(message.get("messageId"), index, url, content_type))
                download.replace(target)
                entry.update(path=f"{FILES_DIR}/{target.name}", content_type=content_type)
        files.append(entry)
    return {**message, "files": files}


def fetch(client: RespondioClient, out: Path, with_files: bool = True,
          say: Callable[[str], None] = print) -> Dict[str, int]:
    """Write the whole workspace to out; returns how many of each were saved."""
    out = Path(out)
    files_dir = out / FILES_DIR
    files_dir.mkdir(parents=True, exist_ok=True)
    counts = {"channels": 0, "contacts": 0, "messages": 0, "files": 0, "files not downloaded": 0}

    channels = list(client.channels())
    (out / CHANNELS_FILE).write_text(json.dumps(channels, ensure_ascii=False, indent=1), encoding="utf-8")
    counts["channels"] = len(channels)

    with open(out / CONTACTS_FILE, "w", encoding="utf-8") as contacts_file, \
            open(out / MESSAGES_FILE, "w", encoding="utf-8") as messages_file:
        for contact in client.contacts():
            contact_id = contact.get("id")
            if contact_id is None:
                continue
            contact = {**contact, "channels": list(client.contact_channels(contact_id))}
            contacts_file.write(json.dumps(contact, ensure_ascii=False) + "\n")
            counts["contacts"] += 1
            for message in client.messages(contact_id):
                message = {**message, "contactId": message.get("contactId") or contact_id}
                if with_files:
                    message = _with_files(client, message, files_dir)
                    for entry in message["files"]:
                        counts["files" if entry.get("path") else "files not downloaded"] += 1
                messages_file.write(json.dumps(message, ensure_ascii=False) + "\n")
                counts["messages"] += 1
            if counts["contacts"] % 100 == 0:
                say(f"... {counts['contacts']} contacts, {counts['messages']} messages so far")
    return counts


def channel_sources(folder: Path) -> Dict[str, str]:
    """{workspace channel id: its source} from the fetched channels.json, if any."""
    path = Path(folder) / CHANNELS_FILE
    if not path.is_file():
        return {}
    try:
        channels = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {str(c.get("id")): str(c.get("source")) for c in channels if isinstance(c, dict) and c.get("id")}
