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

Links to a chat attachment that keep working after they are sent.

A storage link expires within the hour, which is no use in a text message or an
email somebody opens tomorrow. This one is ours: an HMAC binds it to one
attachment and an expiry, and opening it leads to a fresh storage link. It stops
working when the attachment is deleted.
"""

import hashlib
import hmac
import time
from datetime import timedelta
from typing import Optional
from urllib.parse import urlencode

from app.core.config import settings

SHARED_FOR = timedelta(days=30)
SHARED_FILE_ROUTE = "/shared/{attachment_id}"

# SECRET_KEY also signs JWTs and local file links; the prefix keeps one from
# ever validating another.
_PURPOSE = b"chattermate:shared-file:v1\n"
# 128 bits: these links are typed out in text messages, so they stay short
_SIGNATURE_LENGTH = 32


def _signature(attachment_id: int, expires: int) -> str:
    message = _PURPOSE + f"{attachment_id}\n{expires}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()[:_SIGNATURE_LENGTH]


def shared_file_link(attachment_id: int) -> str:
    """The absolute address to send a customer."""
    expires = int(time.time() + SHARED_FOR.total_seconds())
    query = urlencode({"exp": expires, "sig": _signature(attachment_id, expires)})
    path = SHARED_FILE_ROUTE.format(attachment_id=attachment_id)
    return f"{settings.BACKEND_URL.rstrip('/')}{settings.API_V1_STR}/files{path}?{query}"


def opens_shared_file(attachment_id: int, expires: Optional[int], signature: Optional[str]) -> bool:
    """Whether this signature was issued for that attachment and still holds."""
    if expires is None or not signature or expires < time.time():
        return False
    return hmac.compare_digest(_signature(attachment_id, expires).encode(), signature.encode())
