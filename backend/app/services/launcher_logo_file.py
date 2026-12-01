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

The launcher logo's bytes, served from our API host rather than a storage URL.

Storefront pages (Shopify's network_access list among them) can only reach hosts
they declare, and a shared storage host like s3.amazonaws.com can't be declared.
Each upload gets a new file name, so a stored address always names the same
bytes: they are cached in memory by that address, bounded by total size.
"""

import hashlib
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from app.core.logger import get_logger
from app.services.file_storage import read_upload_capped
from app.services.launcher_logo import MAX_LOGO_BYTES

logger = get_logger(__name__)

# Browsers recheck this often, so a replaced logo shows within minutes; the ETag
# makes the recheck a 304. The loader's ?v= only changes within one page view.
LOGO_MAX_AGE = 300
CACHE_MAX_BYTES = 16 * 1024 * 1024

_PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
_JPEG_SIGNATURE = b'\xff\xd8\xff'


class LogoUnavailable(Exception):
    """The stored logo can't be served: gone, too big, or not an image we serve."""


@dataclass(frozen=True)
class LogoFile:
    content: bytes
    content_type: str
    etag: str


def image_content_type(content: bytes) -> Optional[str]:
    """The type from the bytes themselves. Uploads are re-encoded to WebP; PNG and
    JPEG cover anything stored before that. Anything else is never served."""
    if content[:4] == b'RIFF' and content[8:12] == b'WEBP':
        return 'image/webp'
    if content.startswith(_PNG_SIGNATURE):
        return 'image/png'
    if content.startswith(_JPEG_SIGNATURE):
        return 'image/jpeg'
    return None


class _SizeBoundedCache:
    """Least recently used entries go first once the total size passes the cap.
    Locked: sync routes run on several threadpool threads at once."""

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._entries: "OrderedDict[str, LogoFile]" = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[LogoFile]:
        with self._lock:
            hit = self._entries.get(key)
            if hit:
                self._entries.move_to_end(key)
            return hit

    def put(self, key: str, logo: LogoFile) -> None:
        with self._lock:
            if key in self._entries:
                return
            self._entries[key] = logo
            self._size += len(logo.content)
            while self._size > self.max_bytes and self._entries:
                _, dropped = self._entries.popitem(last=False)
                self._size -= len(dropped.content)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._size = 0


_cache = _SizeBoundedCache(CACHE_MAX_BYTES)


def _load(stored: str) -> LogoFile:
    try:
        content = read_upload_capped(stored, MAX_LOGO_BYTES)
    except Exception as e:
        logger.warning(f"Launcher logo unreadable: {e}")
        raise LogoUnavailable() from e
    content_type = image_content_type(content)
    if not content_type:
        logger.warning("Launcher logo is not a PNG, JPEG or WebP; not serving it")
        raise LogoUnavailable()
    etag = f'"{hashlib.sha256(content).hexdigest()[:32]}"'
    return LogoFile(content=content, content_type=content_type, etag=etag)


def logo_file(stored: str) -> LogoFile:
    """The bytes behind a stored logo address. Blocking (storage read on a miss):
    call it from a sync route or a thread."""
    hit = _cache.get(stored)
    if hit:
        return hit
    logo = _load(stored)
    _cache.put(stored, logo)
    return logo
