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

Tell whoever runs this ChatterMate that something needs a person: an email to
OPS_ALERT_EMAIL, at most once an hour per kind. Unset, alerts are only logged.
"""

import asyncio
from email.message import EmailMessage

from app.channels.email import open_smtp, platform_smtp_config
from app.core.config import settings
from app.core.logger import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)

ALERT_EVERY_SECONDS = 3600
_ALERT_KEY = "ops_alert:{}"


async def alert_ops(kind: str, detail: str) -> None:
    """Email the operator about `kind` (a short slug), unless one went out
    in the last hour. Never raises: an alert must not break what raised it."""
    logger.warning(f"Ops alert {kind}: {detail}")
    to = settings.OPS_ALERT_EMAIL
    if not to or not _first_this_hour(kind):
        return
    message = EmailMessage()
    message["From"] = settings.FROM_EMAIL
    message["To"] = to
    message["Subject"] = f"[ChatterMate alert] {kind}"
    message.set_content(f"{detail}\n\nMore of these in the next hour are only logged.\n")
    try:
        await asyncio.to_thread(_send, message)
    except Exception as e:
        logger.error(f"Could not send ops alert {kind}: {e}")


def _first_this_hour(kind: str) -> bool:
    client = get_redis()
    if client is None:
        return True
    try:
        return bool(client.set(_ALERT_KEY.format(kind), "1", nx=True, ex=ALERT_EVERY_SECONDS))
    except Exception as e:
        logger.error(f"Ops alert rate check failed (sending): {e}")
        return True


def _send(message: EmailMessage) -> None:
    with open_smtp(platform_smtp_config(settings.FROM_EMAIL)) as smtp:
        smtp.send_message(message)
