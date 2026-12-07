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
import time
import weakref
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
# A request behind another's read waits this long, then gets a 404 (the visitor
# sees the free icon). Kept far below the read's own timeouts (core/s3.py, ~14 s
# worst case), since each waiter holds a thread every sync route shares.
LOAD_WAIT_SECONDS = 1
FAILURE_RETRY_SECONDS = 60
MAX_REMEMBERED_FAILURES = 2048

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
_guard = threading.Lock()
# A key's lock lives only while someone holds or waits for it.
_loading: "weakref.WeakValueDictionary[str, threading.Lock]" = weakref.WeakValueDictionary()
_failures: dict = {}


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


def _load_lock(stored: str) -> threading.Lock:
    with _guard:
        lock = _loading.get(stored)
        if lock is None:
            lock = _loading[stored] = threading.Lock()
        return lock


def _failed_recently(stored: str) -> bool:
    with _guard:
        return _failures.get(stored, 0) > time.monotonic()


def _note_failure(stored: str) -> None:
    with _guard:
        if len(_failures) >= MAX_REMEMBERED_FAILURES:
            _failures.clear()
        _failures[stored] = time.monotonic() + FAILURE_RETRY_SECONDS


def logo_file(stored: str) -> LogoFile:
    """The bytes behind a stored logo address. Blocking (storage read on a miss):
    call it from a sync route or a thread.

    Every page view of a store asks for its logo, and each waits in a threadpool
    thread, so one storage read runs per logo at a time, a request waits for it
    only briefly, and a failed read isn't retried for a minute."""
    hit = _cache.get(stored)
    if hit:
        return hit
    lock = _load_lock(stored)
    if not lock.acquire(timeout=LOAD_WAIT_SECONDS):
        raise LogoUnavailable()
    try:
        hit = _cache.get(stored)
        if hit:
            return hit
        if _failed_recently(stored):
            raise LogoUnavailable()
        try:
            logo = _load(stored)
        except LogoUnavailable:
            _note_failure(stored)
            raise
        _cache.put(stored, logo)
        return logo
    finally:
        lock.release()


def clear() -> None:
    """Forget every cached logo and failure (tests, and a storage switch)."""
    _cache.clear()
    with _guard:
        _failures.clear()
