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
"""

"""LINE reply tokens, kept briefly so a quick answer goes out through the
Reply API, which doesn't count toward the account's monthly message quota.

A token answers one message once and only for about a minute after LINE sent
the event, so each is stored with a TTL that ends inside that window and is
taken (read and deleted together) when used. Without Redis nothing is stored
and every send goes out as a push.
"""

import asyncio
import time
from datetime import datetime
from typing import Optional

from app.core.logger import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)

# LINE: "use within about one minute" (subject to change), so stop a little
# early rather than spend a request on a token LINE will refuse.
REPLY_TOKEN_WINDOW_SECONDS = 50
_KEY_PREFIX = "line_reply_token"


def _key(account_id, user_id: str) -> str:
    return f"{_KEY_PREFIX}:{account_id}:{user_id}"


def _seconds_left(sent_at: Optional[datetime], now: float) -> int:
    """Whole seconds the token stays usable, counted from when LINE sent the
    event (a redelivered or queued event arrives with less time left)."""
    age = max(0.0, now - sent_at.timestamp()) if sent_at else 0.0
    return int(REPLY_TOKEN_WINDOW_SECONDS - age)


def _store(key: str, token: str, ttl: int) -> None:
    client = get_redis()
    if client is not None:
        client.set(key, token, ex=ttl)


def _take(key: str) -> Optional[str]:
    client = get_redis()
    if client is None:
        return None
    pipe = client.pipeline()  # MULTI/EXEC: no other send can read it in between
    pipe.get(key)
    pipe.delete(key)
    return pipe.execute()[0]


async def remember(account_id, user_id: str, token: Optional[str],
                   sent_at: Optional[datetime], now: Optional[float] = None) -> None:
    """Keep the newest message's token for the conversation. Never raises."""
    if not token or not user_id:
        return
    ttl = _seconds_left(sent_at, time.time() if now is None else now)
    if ttl <= 0:
        return
    try:
        await asyncio.to_thread(_store, _key(account_id, user_id), token, ttl)
    except Exception as e:
        logger.warning(f"LINE reply token not stored, replies will push: {e}")


async def take(account_id, user_id: str) -> Optional[str]:
    """The conversation's unused token, if one is still fresh; it can't be
    taken twice. Never raises."""
    try:
        return await asyncio.to_thread(_take, _key(account_id, user_id))
    except Exception as e:
        logger.warning(f"LINE reply token lookup failed, pushing instead: {e}")
        return None
