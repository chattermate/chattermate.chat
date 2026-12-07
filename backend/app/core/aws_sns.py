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

Checking that an HTTPS notification really comes from AWS SNS: its signature,
made with the certificate SNS names, which must be served by SNS itself.
"""

import base64
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509 import load_pem_x509_certificate

from app.core.logger import get_logger

logger = get_logger(__name__)

NOTIFICATION = "Notification"
SUBSCRIPTION_CONFIRMATION = "SubscriptionConfirmation"
UNSUBSCRIBE_CONFIRMATION = "UnsubscribeConfirmation"

# Signed-string field order per SNS message type
_SIGN_FIELDS = {
    NOTIFICATION: ["Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"],
    SUBSCRIPTION_CONFIRMATION: ["Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"],
    UNSUBSCRIBE_CONFIRMATION: ["Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"],
}

# Only genuine SNS endpoints — NOT any *.amazonaws.com (e.g. an attacker could
# host a spoofed cert on *.s3.amazonaws.com). AWS SNS uses sns.<region>.amazonaws.com.
_SNS_HOST_RE = re.compile(r"^sns\.[a-z0-9-]+\.amazonaws\.com$")

CERT_TIMEOUT_SECONDS = 10.0
MAX_CERT_BYTES = 16 * 1024
_CERT_CACHE_SIZE = 32
_cert_cache: "OrderedDict[str, bytes]" = OrderedDict()


def valid_sns_url(url: Optional[str]) -> bool:
    parsed = urlparse(url or "")
    return parsed.scheme == "https" and parsed.hostname is not None and \
        bool(_SNS_HOST_RE.match(parsed.hostname))


def string_to_sign(body: dict) -> Optional[str]:
    fields = _SIGN_FIELDS.get(body.get("Type"))
    if not fields:
        return None
    return "".join(f"{key}\n{body[key]}\n" for key in fields if body.get(key) is not None)


def _fresh(body: dict, max_age: timedelta) -> bool:
    try:
        sent = datetime.fromisoformat(str(body.get("Timestamp", "")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return abs(datetime.now(timezone.utc) - sent) <= max_age


async def verify_message(body: dict, topic_arn: Optional[str] = None, require_v2: bool = False,
                         max_age: Optional[timedelta] = None) -> bool:
    """True when `body` is an SNS message signed by SNS. With `topic_arn` it
    must come from that topic; `require_v2` refuses SHA-1 signatures; with
    `max_age` an older (replayed) message is refused."""
    if topic_arn and body.get("TopicArn") != topic_arn:
        return False
    version = body.get("SignatureVersion")
    if version not in ("1", "2") or (require_v2 and version != "2"):
        return False
    if max_age is not None and not _fresh(body, max_age):
        return False
    cert_url = body.get("SigningCertURL", "")
    signed = string_to_sign(body)
    signature = body.get("Signature")
    if not valid_sns_url(cert_url) or not signed or not signature:
        return False
    try:
        public_key = load_pem_x509_certificate(await fetch_cert(cert_url)).public_key()
        algorithm = hashes.SHA256() if version == "2" else hashes.SHA1()
        public_key.verify(base64.b64decode(signature), signed.encode(), padding.PKCS1v15(), algorithm)
        return True
    except Exception as e:
        logger.error(f"SNS signature verification failed: {e}")
        return False


async def fetch_cert(url: str) -> bytes:
    """SNS's signing certificate, kept in a small cache."""
    if url in _cert_cache:
        _cert_cache.move_to_end(url)
        return _cert_cache[url]
    async with httpx.AsyncClient(timeout=CERT_TIMEOUT_SECONDS, follow_redirects=False) as client:
        response = await client.get(url)
    response.raise_for_status()
    if len(response.content) > MAX_CERT_BYTES:
        raise ValueError("SNS certificate too large")
    _cert_cache[url] = response.content
    while len(_cert_cache) > _CERT_CACHE_SIZE:
        _cert_cache.popitem(last=False)
    return response.content


async def confirm_subscription(body: dict) -> bool:
    """Visit a verified SubscriptionConfirmation's SubscribeURL. Only an SNS
    URL is visited, so a forged one can't make us fetch anything else."""
    url = body.get("SubscribeURL")
    if body.get("Type") != SUBSCRIPTION_CONFIRMATION or not valid_sns_url(url):
        return False
    try:
        async with httpx.AsyncClient(timeout=CERT_TIMEOUT_SECONDS, follow_redirects=False) as client:
            (await client.get(url)).raise_for_status()
        return True
    except Exception as e:
        logger.error(f"SNS subscription confirmation failed: {e}")
        return False
